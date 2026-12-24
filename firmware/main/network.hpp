#pragma once
#include "edge/wire.hpp"
#include "esp_event.h"
#include "esp_netif.h"
#include "esp_wifi.h"
#include "mqtt_client.h"
#include "nvs_flash.h"
#include <atomic>
#include <cstring>
#include <cstdio>
// Local trusted-hotspot MQTT connection. Credentials remain in RAM.
// MQTT PUBACK is transport-level only. Record reclaim requires our explicit CONFIRM.
class Network {
public:
    struct Settings{char ssid[33],password[65],uri[128],session[64];};
    using Receive=void(*)(const wire::Packet&);
    bool begin(const Settings& configuration,Receive receive){
        if(initialized)return false;
        if(!terminated(configuration.ssid,sizeof configuration.ssid)||
           !terminated(configuration.password,sizeof configuration.password)||
           !terminated(configuration.uri,sizeof configuration.uri)||
           !terminated(configuration.session,sizeof configuration.session)||
           !configuration.ssid[0]||std::strncmp(configuration.uri,"mqtt://",7)!=0||
           !configuration.session[0])return false;
        for(const char* p=configuration.session;*p;++p)
            if(!((*p>='a'&&*p<='z')||(*p>='A'&&*p<='Z')||(*p>='0'&&*p<='9')||*p=='_'||*p=='-'))return false;
        std::snprintf(command_topic,sizeof command_topic,"blackbox/%s/cmd",configuration.session);
        std::snprintf(event_topic,sizeof event_topic,"blackbox/%s/evt",configuration.session);
        std::memcpy(broker,configuration.uri,sizeof broker);handler=receive;
        if(nvs_flash_init()!=ESP_OK)return false;
        if(esp_netif_init()!=ESP_OK)return false;
        esp_err_t status=esp_event_loop_create_default();
        if(status!=ESP_OK&&status!=ESP_ERR_INVALID_STATE)return false;
        if(!esp_netif_create_default_wifi_sta())return false;
        wifi_init_config_t init=WIFI_INIT_CONFIG_DEFAULT();
        if(esp_wifi_init(&init)!=ESP_OK || esp_wifi_set_storage(WIFI_STORAGE_RAM)!=ESP_OK)return false;
        esp_mqtt_client_config_t mqtt_cfg{};
        mqtt_cfg.broker.address.uri=broker;mqtt_cfg.buffer.size=1024;mqtt_cfg.buffer.out_size=1024;
        client=esp_mqtt_client_init(&mqtt_cfg);
        if(!client||esp_mqtt_client_register_event(client,MQTT_EVENT_ANY,mqtt_event,this)!=ESP_OK)return false;
        if(esp_event_handler_register(WIFI_EVENT,ESP_EVENT_ANY_ID,wifi_event,this)!=ESP_OK||
           esp_event_handler_register(IP_EVENT,IP_EVENT_STA_GOT_IP,wifi_event,this)!=ESP_OK)return false;
        wifi_config_t wifi{};
        std::memcpy(wifi.sta.ssid,configuration.ssid,std::strlen(configuration.ssid));
        std::memcpy(wifi.sta.password,configuration.password,std::strlen(configuration.password));
        wifi.sta.threshold.authmode=configuration.password[0]?WIFI_AUTH_WPA2_PSK:WIFI_AUTH_OPEN;
        // Accept both hash-to-element and hunting-and-pecking for WPA3 hotspots.
        wifi.sta.sae_pwe_h2e=WPA3_SAE_PWE_BOTH;
        initialized=true;
        return esp_wifi_set_mode(WIFI_MODE_STA)==ESP_OK&&esp_wifi_set_config(WIFI_IF_STA,&wifi)==ESP_OK&&esp_wifi_start()==ESP_OK;
    }
    bool connected()const{return online.load();}
    void status(uint32_t (&info)[6])const{
        info[0]=associated.load();info[1]=has_ip.load();info[2]=connected();
        info[3]=disconnects.load();info[4]=reason.load();info[5]=broker_errors.load();
    }
    bool publish(wire::Type type,uint32_t request,const void* data,size_t length){
        if(!online.load()||length>600)return false;
        wire::Header h{wire::Magic,uint16_t(type),uint16_t(length),request,0};
        Crc32 crc;crc.update(&h,offsetof(wire::Header,crc));crc.update(data,length);h.crc=crc.value();
        uint8_t buffer[sizeof h+600];
        std::memcpy(buffer,&h,sizeof h);if(length)std::memcpy(buffer+sizeof h,data,length);
        return esp_mqtt_client_enqueue(client,event_topic,reinterpret_cast<char*>(buffer),sizeof h+length,1,0,true)>=0;
    }
private:
    static bool terminated(const char* value,size_t n){return std::memchr(value,0,n)!=nullptr;}
    static void wifi_event(void* context,esp_event_base_t base,int32_t id,void* event){
        auto* self=static_cast<Network*>(context);
        if(base==WIFI_EVENT&&id==WIFI_EVENT_STA_START)esp_wifi_connect();
        else if(base==WIFI_EVENT&&id==WIFI_EVENT_STA_CONNECTED)self->associated.store(true);
        else if(base==WIFI_EVENT&&id==WIFI_EVENT_STA_DISCONNECTED){
            self->associated.store(false);self->has_ip.store(false);
            ++self->disconnects;
            if(event)self->reason.store(static_cast<wifi_event_sta_disconnected_t*>(event)->reason);
            self->online.store(false);esp_wifi_connect();
        }else if(base==IP_EVENT&&id==IP_EVENT_STA_GOT_IP){
            self->has_ip.store(true);
            if(self->mqtt_started)return;
            self->mqtt_started=esp_mqtt_client_start(self->client)==ESP_OK;
        }
    }
    static void mqtt_event(void* context,esp_event_base_t,int32_t id,void* event){
        auto* self=static_cast<Network*>(context);auto* e=static_cast<esp_mqtt_event_handle_t>(event);
        if(id==MQTT_EVENT_ERROR){++self->broker_errors;}
        else if(id==MQTT_EVENT_CONNECTED){
            self->online.store(true);esp_mqtt_client_subscribe(self->client,self->command_topic,1);
        }else if(id==MQTT_EVENT_DISCONNECTED){self->online.store(false);}
        else if(id==MQTT_EVENT_DATA&&self->handler&&e->data_len==e->total_data_len&&
                e->topic_len==int(std::strlen(self->command_topic))&&
                std::memcmp(e->topic,self->command_topic,e->topic_len)==0&&
                e->data_len>=int(sizeof(wire::Header))&&e->data_len<=64){
            static wire::Packet packet;
            std::memcpy(&packet.header,e->data,sizeof packet.header);
            const size_t n=e->data_len-sizeof packet.header;
            if(n!=packet.header.length)return;
            std::memcpy(packet.bytes.data(),e->data+sizeof packet.header,n);
            if(wire::valid(packet))self->handler(packet);
        }
    }
    bool initialized=false,mqtt_started=false;
    std::atomic<uint32_t> disconnects{0},reason{0},broker_errors{0};
    std::atomic<bool> associated{false},has_ip{false};
    std::atomic<bool> online{false};esp_mqtt_client_handle_t client=nullptr;Receive handler=nullptr;
    char broker[128]{},command_topic[88]{},event_topic[88]{};
};
