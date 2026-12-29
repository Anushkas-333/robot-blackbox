#pragma once
#include "driver/i2c_master.h"
#include "driver/gpio.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include <cstdint>
#include <algorithm>
#include <initializer_list>
// Optional alternative ADXL345 and GY-521. Common acceleration scale: 4096 counts/g.
class MotionSensor {
    i2c_master_bus_handle_t bus=nullptr;
    i2c_master_dev_handle_t device=nullptr;
    bool adxl=false;
public:
    bool write(uint8_t reg,uint8_t value){
        uint8_t command[2]={reg,value};
        return i2c_master_transmit(device,command,2,100)==ESP_OK;
    }
    bool read(uint8_t reg,void* data,size_t size){
        return i2c_master_transmit_receive(device,&reg,1,static_cast<uint8_t*>(data),size,100)==ESP_OK;
    }
    bool stop(){
        if(!device)return true;
        // Don't leave the FIFO filling (or the data-ready IRQ firing) while idle.
        if(adxl)return write(0x2e,0)&&write(0x2d,0)&&write(0x38,0);
        return write(0x38,0)&&write(0x23,0)&&write(0x6a,0);
    }
    bool reset_fifo(){
        if(adxl)return write(0x38,0)&&write(0x38,0x8a);
        // MPU-6050: USER_CTRL.FIFO_EN must already be clear before FIFO_RESET.
        if(!stop()||!write(0x6a,0x04))return false;
        for(int attempt=0;attempt<10;attempt++){
            uint8_t control=0;
            if(!read(0x6a,&control,1))return false;
            if(control&0x04){vTaskDelay(1);continue;}
            // INT_STATUS is read-to-clear. Drain *previous* status only while
            // quiescent. The first poll of the new stream still checks overflow.
            uint8_t old_status=0, count[2]{};
            if(!read(0x3a,&old_status,1)||!read(0x72,count,2)||count[0]||count[1])return false;
            return write(0x6a,0x40)&&write(0x38,0x11)&&write(0x23,0x08);
        }
        return false;
    }
    bool begin(){
        if(!bus){
            i2c_master_bus_config_t cfg{};
            cfg.i2c_port=I2C_NUM_0;cfg.sda_io_num=GPIO_NUM_8;cfg.scl_io_num=GPIO_NUM_9;
            cfg.clk_source=I2C_CLK_SRC_DEFAULT;cfg.glitch_ignore_cnt=7;cfg.flags.enable_internal_pullup=1;
            if(i2c_new_master_bus(&cfg,&bus)!=ESP_OK)return false;
        }
        if(!device){
            uint16_t address=0;
            for(uint16_t candidate:{0x68,0x69,0x53,0x1d}){
                if(i2c_master_probe(bus,candidate,100)==ESP_OK){address=candidate;break;}
            }
            if(!address)return false;
            adxl=address==0x53||address==0x1d;
            i2c_device_config_t cfg{};cfg.dev_addr_length=I2C_ADDR_BIT_LEN_7;
            cfg.device_address=address;cfg.scl_speed_hz=400000;
            if(i2c_master_bus_add_device(bus,&cfg,&device)!=ESP_OK)return false;
        }
        uint8_t id=0;
        if(adxl){
            if(!read(0,&id,1)||id!=0xe5)return false;
            return write(0x2d,0)&&write(0x2c,0x0b)&&write(0x31,0x0a)&&
                   write(0x2f,0)&&reset_fifo()&&write(0x2e,0x03)&&write(0x2d,0x08);
        }
        if(!read(0x75,&id,1) || (id!=0x68 && id!=0x69))return false;
        if(!write(0x6b,1)||!stop())return false;
        vTaskDelay(pdMS_TO_TICKS(100));
        if(!write(0x19,4)||!write(0x1a,3)||!write(0x1c,0x10))return false;
        // Let the new scale and low-pass filter settle before admitting sample 0.
        vTaskDelay(pdMS_TO_TICKS(50));
        return reset_fifo();
    }
    // Return -1 for I2C failure, -2 for FIFO overflow (unknown loss count).
    int poll(int16_t output[][3],size_t capacity){
        if(adxl){
            uint8_t status=0,count=0;
            if(!read(0x30,&status,1)||!read(0x39,&count,1))return -1;
            if(status&1){reset_fifo();return -2;}
            size_t n=std::min(capacity,size_t(count&0x3f));
            for(size_t i=0;i<n;i++){
                uint8_t xyz[6];
                if(!read(0x32,xyz,6))return -1;
                for(size_t axis=0;axis<3;axis++){
                    auto raw=static_cast<int16_t>((unsigned(xyz[2*axis+1])<<8)|xyz[2*axis]);
                    output[i][axis]=static_cast<int16_t>(std::clamp(int(raw)*16,-32768,32767));
                }
            }
            return int(n);
        }
        uint8_t status=0,count[2]{};
        if(!read(0x3a,&status,1)||!read(0x72,count,2))return -1;
        unsigned bytes=(unsigned(count[0])<<8)|count[1];
        if((status&0x10)||bytes>=1024){reset_fifo();return -2;}
        size_t samples=std::min(capacity,size_t(bytes/6));
        if(samples==0)return 0;
        uint8_t raw[120];
        if(samples>20||!read(0x74,raw,samples*6))return -1;
        for(size_t i=0;i<samples;i++)for(size_t axis=0;axis<3;axis++)
            output[i][axis]=static_cast<int16_t>((unsigned(raw[6*i+2*axis])<<8)|raw[6*i+2*axis+1]);
        return int(samples);
    }
};
