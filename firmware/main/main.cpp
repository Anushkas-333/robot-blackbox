#include "classifier.hpp"
#include "sensor.hpp"
#include "network.hpp"
#include "edge/detector.hpp"
#include "edge/journal.hpp"
#include "edge/wire.hpp"
#include "firmware_assets/trigger.h"
#include "driver/uart.h"
#include "driver/gpio.h"
#include "esp_partition.h"
#include "esp_timer.h"
#include "esp_log.h"
#include "esp_heap_caps.h"
#include "freertos/FreeRTOS.h"
#include "freertos/queue.h"
#include "freertos/semphr.h"
#include "freertos/task.h"
#include <atomic>
#include <cmath>
#include <cstring>

namespace {
constexpr uart_port_t Port=UART_NUM_0;
constexpr uint16_t MotionBlock=0x42;
constexpr size_t StorageDepth=3;
constexpr uint32_t SampleLimit=0x7fffffffu;
QueueHandle_t commands=nullptr,storage_jobs=nullptr,uploads=nullptr;
SemaphoreHandle_t tx_lock=nullptr;
std::atomic<unsigned> mode{0};
std::atomic<uint32_t> epoch{0};
std::atomic<uint32_t> received{0},bad_frames{0},rx_drops{0},missing_samples{0},
    abandoned_windows{0},inference_drops{0},detected{0},inferred{0},inference_errors{0},storage_drops{0},committed{0},
    storage_errors{0},sensor_errors{0},sensor_overflows{0},upload_errors{0},
    model_arena{0},arena_allocated{0},last_us{0},max_us{0},load_percent{0};
TaskHandle_t sensor_handle=nullptr;
class PartitionStorage:public Journal::Storage{
    const esp_partition_t* partition=nullptr;
public:
    bool init(){partition=esp_partition_find_first(ESP_PARTITION_TYPE_DATA,esp_partition_subtype_t(0x40),"incidents");return partition!=nullptr;}
    bool read(size_t p,void* data,size_t n)override{return partition&&esp_partition_read(partition,p,data,n)==ESP_OK;}
    bool write(size_t p,const void* data,size_t n)override{return partition&&esp_partition_write(partition,p,data,n)==ESP_OK;}
    bool erase(size_t p,size_t n)override{return partition&&esp_partition_erase_range(partition,p,n)==ESP_OK;}
    size_t size()const override{return partition?partition->size:0;}
} flash;
Journal journal(flash);
Classifier classifier;
Network network;
Detector detector;
Recorder recorder;
enum class JobKind:uint32_t{Append,Download,Confirm};
struct StorageJob{
    JobKind kind;
    uint32_t request,mode,rate,arg;
    bool remote=false;
    Record record;
};
struct SavedRecord{Journal::Header header;Clip clip;};
static_assert(sizeof(SavedRecord)==wire::Limit);
struct Upload{uint32_t request;bool remote;SavedRecord data;};
wire::Packet outgoing;
void send(wire::Type type,uint32_t request,const void* data=nullptr,size_t n=0){
    if(xSemaphoreTake(tx_lock,portMAX_DELAY)!=pdTRUE)return;
    if(wire::set(outgoing,type,request,data,n)){
        int h=uart_write_bytes(Port,&outgoing.header,sizeof outgoing.header);
        int b=n?uart_write_bytes(Port,outgoing.bytes.data(),n):0;
        if(h!=sizeof outgoing.header||b!=int(n))++upload_errors;
    }
    xSemaphoreGive(tx_lock);
}
void error(uint32_t seq,const char* message){send(wire::Error,seq,message,std::strlen(message));}
void ack(uint32_t seq){send(wire::Ack,seq);}
void remote_error(uint32_t seq,const char* message){network.publish(wire::Error,seq,message,std::strlen(message));}
void remote_command(const wire::Packet& packet){
    if(packet.header.length!=4||(packet.header.type!=wire::Dump&&packet.header.type!=wire::Confirm))return;
    static StorageJob job;
    job.kind=packet.header.type==wire::Dump?JobKind::Download:JobKind::Confirm;
    job.request=packet.header.sequence;job.arg=wire::get<uint32_t>(packet.bytes.data());job.remote=true;
    if(job.kind==JobKind::Download&&job.arg>2){remote_error(job.request,"invalid policy");return;}
    if(xQueueSend(storage_jobs,&job,0)!=pdTRUE){++storage_drops;remote_error(job.request,"storage queue full");}
}
void receive_task(void*){
    static wire::Packet packet;wire::Parser parser;
    uint8_t chunk[128];int64_t last=esp_timer_get_time();
    for(;;){
        int n=uart_read_bytes(Port,chunk,sizeof chunk,pdMS_TO_TICKS(20));
        if(n<=0){if(esp_timer_get_time()-last>500000)parser.reset();continue;}
        last=esp_timer_get_time();
        for(int i=0;i<n;i++){
            if(parser.push(chunk[i],packet)){
                ++received;
                if(xQueueSend(commands,&packet,0)!=pdTRUE){++rx_drops;error(packet.header.sequence,"input queue full");}
            }
        }
        bad_frames.store(parser.rejected);
    }
}
struct Score{
    uint32_t id,elapsed,arena,count;
    int8_t input[256];
    int8_t output[3];
};
bool score_record(Record& r,unsigned model,uint32_t seq,bool report){
    static Score score;
    size_t count=0;int8_t output[3]{};
    gpio_set_level(GPIO_NUM_6,1);int64_t t=esp_timer_get_time();
    bool ok=classifier.evaluate(r.samples,score.input,count,output);
    uint32_t elapsed=uint32_t(esp_timer_get_time()-t);gpio_set_level(GPIO_NUM_6,0);
    if(!ok){++inference_errors;error(seq,"inference failed");return false;}
    ++inferred;
    last_us.store(elapsed);if(elapsed>max_us.load())max_us.store(elapsed);
    r.score=output[model==1?cnn_collision_output:collision_output];
#ifdef BLACKBOX_MOTION_MODEL
    if(model==2)r.score=output[motion_target_output];
#else
    (void)model;
#endif
    if(report){
        score.id=uint32_t(r.id);score.elapsed=elapsed;score.arena=classifier.used();score.count=count;
        // Pack count input bytes followed by the three output values.

        static uint8_t message[16+256+3];
        std::memcpy(message,&score,16);std::memcpy(message+16,score.input,count);
        std::memcpy(message+16+count,output,3);
        send(wire::Score,seq,message,16+count+3);
    }
    return true;
}
void enqueue_record(const Record& r,uint32_t source,uint32_t rate){
    static StorageJob request;
    request.remote=false;request.kind=JobKind::Append;request.request=0;request.mode=source;request.rate=rate;request.record=r;
    if(xQueueSend(storage_jobs,&request,0)!=pdTRUE)++storage_drops;
}
void send_status(uint32_t request){
    const uint32_t values[]={received.load(),bad_frames.load(),rx_drops.load(),missing_samples.load(),
        detected.load(),inferred.load(),inference_errors.load(),storage_drops.load(),committed.load(),
        storage_errors.load(),sensor_errors.load(),sensor_overflows.load(),upload_errors.load(),
        model_arena.load(),arena_allocated.load(),last_us.load(),max_us.load(),
        uint32_t(esp_get_free_heap_size()),uint32_t(esp_get_minimum_free_heap_size()),
        uint32_t(heap_caps_get_free_size(MALLOC_CAP_INTERNAL|MALLOC_CAP_8BIT)),load_percent.load(), abandoned_windows.load(),uint32_t(heap_caps_get_total_size(MALLOC_CAP_SPIRAM)),uint32_t(heap_caps_get_free_size(MALLOC_CAP_SPIRAM)),uint32_t(network.connected()),inference_drops.load()};
    send(wire::Status,request,values,sizeof values);
}
enum class InferenceKind:uint32_t{Configure,Fixture,Flush,Incident};
struct InferenceJob{
    InferenceKind kind;
    uint32_t request,source,model,generation;
    Record record;
};
std::atomic<uint32_t> selected_model{0};
QueueHandle_t inference_jobs=nullptr;
// Single owner of the interpreter and fixture recorder. Triggering continues
// independently while the inference task is busy.
void inference_task(void*){
    static InferenceJob job;
    static uint8_t saved[8+sizeof(Clip)];
    bool model_ready=classifier.begin(0);
    model_arena.store(classifier.used());arena_allocated.store(classifier.allocated);
    unsigned current_model=0;
    for(;;){
        xQueueReceive(inference_jobs,&job,portMAX_DELAY);
        if(job.kind==InferenceKind::Configure){
            unsigned requested=job.source,which=job.model;
            if(requested<=1 || which==2){
                const unsigned old_model=current_model;
                if(!classifier.begin(which)){
                    model_ready=classifier.begin(old_model);
                    error(job.request,"model unavailable or allocation failed");continue;
                }
                current_model=which;model_ready=true;
            }
            selected_model.store(which);
            model_arena.store(classifier.used());arena_allocated.store(classifier.allocated);
            recorder.clear();mode.store(requested);++epoch;ack(job.request);continue;
        }
        if(job.generation!=epoch.load()){++inference_drops;continue;}
        if(job.kind==InferenceKind::Fixture){
            if(!model_ready){error(job.request,"model unavailable");continue;}
            if(score_record(job.record,selected_model.load(),job.request,true)){
                recorder.offer(job.record);ack(job.request);
            }
        }else if(job.kind==InferenceKind::Flush){
            for(size_t i=0;i<recorder.size();i++){
                const auto& e=recorder.get(i);int32_t v[2]={e.id,e.score};
                std::memcpy(saved,v,8);std::memcpy(saved+8,e.samples.data(),sizeof(Clip));
                send(wire::Saved,job.request,saved,sizeof saved);
            }
            recorder.clear();ack(job.request);
        }else{
            unsigned source=job.source,model=selected_model.load();
            if(source==3&&model==0){
                // A clearly labeled physical threshold baseline until actual data are collected.
                float peak=extract_features(job.record.samples)[4];
                job.record.score=int8_t(std::clamp(peak*64.f-128.f,-128.f,127.f));
            }else if(!model_ready||!score_record(job.record,model,job.request,true))continue;
            enqueue_record(job.record,source==1?(model==1?2:0):(model==2?3:1),source==1?1000:200);
        }
    }
}
void processing_task(void*){
    static wire::Packet packet;static StorageJob job;static InferenceJob inference;
    uint32_t next=0,base=0,arrival=0,generation=0;bool started=false;
    for(;;){
        xQueueReceive(commands,&packet,portMAX_DELAY);
        const auto &h=packet.header;const uint8_t* b=packet.bytes.data();
        const unsigned current=mode.load();
        const uint32_t actual_generation=epoch.load();
        if(generation!=actual_generation){
            if(detector.active()){++abandoned_windows;}
            detector.reset();next=base=arrival=0;started=false;generation=actual_generation;
        }
        inference.request=h.sequence;inference.generation=generation;
        if(h.type==wire::Mode&&h.length==8){
            unsigned requested=wire::get<uint32_t>(b),which=wire::get<uint32_t>(b+4);
            // Mode 0 also accepts held-out motion clips for on-board comparisons.
            // Mode 1 remains torque-only. No fixture writes to the flash journal.
            if(requested>3 || which>2 || (requested==1&&which>1) ||
               (requested==2&&which!=0) || (requested==3&&which!=0&&which!=2)){
                error(h.sequence,"unsupported mode/model");continue;
            }
            inference.kind=InferenceKind::Configure;inference.source=requested;inference.model=which;
            if(xQueueSend(inference_jobs,&inference,0)!=pdTRUE){++inference_drops;error(h.sequence,"inference queue full");}
        }else if(h.type==wire::ClipInput&&h.length==4+sizeof(Clip)&&current==0){
            inference.record.id=wire::get<int32_t>(b);inference.record.arrival=arrival++;
            if(inference.record.id<0){error(h.sequence,"invalid clip ID");continue;}
            std::memcpy(inference.record.samples.data(),b+4,sizeof(Clip));
            bool finite=true;for(float v:inference.record.samples)if(!std::isfinite(v)){finite=false;break;}
            if(!finite){error(h.sequence,"nonfinite clip");continue;}
            inference.kind=InferenceKind::Fixture;
            if(xQueueSend(inference_jobs,&inference,0)!=pdTRUE){++inference_drops;error(h.sequence,"inference queue full");}
        }else if(h.type==wire::Flush&&h.length==0&&current==0){
            inference.kind=InferenceKind::Flush;
            if(xQueueSend(inference_jobs,&inference,0)!=pdTRUE){++inference_drops;error(h.sequence,"inference queue full");}
        }else if(((h.type==wire::Stream&&current==1)||(h.type==MotionBlock&&current==3))&&
                 h.length>=8&&(h.length-4)%4==0){
            uint32_t start=wire::get<uint32_t>(b),count=(h.length-4)/4;
            if(start>SampleLimit-count){if(h.type==wire::Stream)error(h.sequence,"sample index overflow");continue;}
            if(!started||start!=next){
                if(started&&start>next){missing_samples.fetch_add(start-next);}
                if(detector.active()){++abandoned_windows;}
                detector.reset();base=start;started=true;
            }
            next=start+count;
            for(size_t k=0;k<count;k++){
                float value=wire::get<float>(b+4+4*k);
                if(!std::isfinite(value)){
                    ++missing_samples;if(detector.active()){++abandoned_windows;}
                    detector.reset();base=start+uint32_t(k)+1;continue;
                }
                gpio_set_level(GPIO_NUM_5,1);
                bool event=detector.push(value,current==1?trigger_nm:0.25f,inference.record,
                                         current==1?trigger_span:8,current==1?trigger_multiplier:5.f);
                gpio_set_level(GPIO_NUM_5,0);
                if(!event)continue;
                inference.record.id+=int(base);inference.record.arrival=int(uint32_t(esp_timer_get_time()/1000));++detected;
                inference.kind=InferenceKind::Incident;inference.source=current;
                if(xQueueSend(inference_jobs,&inference,0)!=pdTRUE)++inference_drops;
            }
            if(h.type==wire::Stream)ack(h.sequence);
        }else if(h.type==wire::Stats&&h.length==0)send_status(h.sequence);
        else if((h.type==wire::Dump||h.type==wire::Confirm)&&h.length==4){
            job.kind=h.type==wire::Dump?JobKind::Download:JobKind::Confirm;
            job.request=h.sequence;job.arg=wire::get<uint32_t>(b);job.remote=false;
            if(job.kind==JobKind::Download&&job.arg>2){error(h.sequence,"invalid policy");continue;}
            if(xQueueSend(storage_jobs,&job,0)!=pdTRUE){++storage_drops;error(h.sequence,"storage queue full");}
        }else if(h.type==wire::NetworkQuery&&h.length==0){
            uint32_t info[6]{};network.status(info);
            send(wire::NetworkStatus,h.sequence,info,sizeof info);
        }else if(h.type==wire::Wifi&&h.length==sizeof(Network::Settings)){
            Network::Settings settings{};std::memcpy(&settings,b,sizeof settings);
            if(network.begin(settings,remote_command))ack(h.sequence);else error(h.sequence,"Wi-Fi configuration failed; restart to retry");
            std::memset(&settings,0,sizeof settings);
        }else if(h.type==wire::Query&&h.length==4){
            uint32_t value=wire::get<uint32_t>(b);
            if(value>75){error(h.sequence,"load must be 0..75");continue;}
            load_percent.store(value);ack(h.sequence);
        }else if(h.type!=MotionBlock)error(h.sequence,"invalid command");
    }
}
void storage_task(void*){
    static StorageJob job;static Upload upload;
    journal.recover();
    for(;;){
        xQueueReceive(storage_jobs,&job,portMAX_DELAY);
        if(job.kind==JobKind::Append){
            gpio_set_level(GPIO_NUM_7,1);
            if(journal.append(job.record,job.mode,job.rate))++committed;else ++storage_errors;
            gpio_set_level(GPIO_NUM_7,0);
        }else if(job.kind==JobKind::Confirm){
            bool ok=journal.acknowledge(job.arg);
            if(job.remote){if(ok)network.publish(wire::Ack,job.request,nullptr,0);else remote_error(job.request,"unknown record or ACK write failed");}
            else if(ok)ack(job.request);else error(job.request,"unknown record or ACK write failed");
        }else{
            size_t slot=journal.select(job.arg);
            if(slot==journal.slots()){if(job.remote)network.publish(wire::Ack,job.request,nullptr,0);else ack(job.request);continue;}
            upload.request=job.request;upload.remote=job.remote;
            if(!journal.read_slot(slot,upload.data.header,upload.data.clip)){++storage_errors;if(job.remote)remote_error(job.request,"read failed");else error(job.request,"read failed");continue;}
            if(xQueueSend(uploads,&upload,0)!=pdTRUE){++upload_errors;if(job.remote)remote_error(job.request,"upload queue busy");else error(job.request,"upload queue busy");}
        }
    }
}
void upload_task(void*){
    static Upload upload;
    TickType_t last=0;
    for(;;){
        xQueueReceive(uploads,&upload,portMAX_DELAY);
        TickType_t now=xTaskGetTickCount();
        if(last!=0 && now-last<pdMS_TO_TICKS(4000))vTaskDelay(pdMS_TO_TICKS(4000)-(now-last));
        if(upload.remote){
            const auto* bytes=reinterpret_cast<const uint8_t*>(&upload.data);
            for(size_t offset=0;offset<sizeof upload.data;offset+=512){
                uint8_t body[12+512];const size_t n=std::min(size_t(512),sizeof upload.data-offset);
                uint32_t header[3]={upload.data.header.sequence,uint32_t(offset),sizeof(upload.data)};
                std::memcpy(body,header,12);std::memcpy(body+12,bytes+offset,n);
                if(!network.publish(wire::Chunk,upload.request,body,12+n)){++upload_errors;break;}
                vTaskDelay(pdMS_TO_TICKS(500));
            }
        }else send(wire::Inventory,upload.request,&upload.data,sizeof upload.data);
        last=xTaskGetTickCount();
    }
}
void IRAM_ATTR sensor_interrupt(void*){
    BaseType_t woken=pdFALSE;
    if(sensor_handle)vTaskNotifyGiveFromISR(sensor_handle,&woken);
    if(woken)portYIELD_FROM_ISR();
}
void motion_task(void*){
    MotionSensor sensor;bool running=false;uint32_t previous=0,index=0;
    static int16_t samples[20][3];
    static uint8_t raw[4+20*6];
    static float magnitudes[20];
    static wire::Packet packet;
    for(;;){
        unsigned current=mode.load();uint32_t e=epoch.load();
        if(running&&(current<2||e!=previous)){
            if(!sensor.stop()){++sensor_errors;vTaskDelay(pdMS_TO_TICKS(50));continue;}
            running=false;
        }
        if(current<2){vTaskDelay(pdMS_TO_TICKS(50));continue;}
        if(!running||e!=previous){
            if(!sensor.begin()){++sensor_errors;vTaskDelay(pdMS_TO_TICKS(1000));continue;}
            index=0;running=true;previous=e;
        }
        ulTaskNotifyTake(pdTRUE,pdMS_TO_TICKS(25));
        if(epoch.load()!=e||mode.load()!=current)continue;
        int n=sensor.poll(samples,20);
        if(n<0){
            if(n==-2)++sensor_overflows;else ++sensor_errors;
            // Unknown exact count: terminate the current time segment and expose an explicit discontinuity.
            index+=1;continue;
        }
        if(n==0)continue;
        if(epoch.load()!=e)continue;
        std::memcpy(raw,&index,4);std::memcpy(raw+4,samples,n*6);
        if(current==2)send(wire::RawMotion,0,raw,4+n*6);
        else {
            for(int i=0;i<n;i++){
                float x=samples[i][0]/4096.f,y=samples[i][1]/4096.f,z=samples[i][2]/4096.f;
                magnitudes[i]=std::sqrt(x*x+y*y+z*z);
            }
            std::memcpy(packet.bytes.data(),&index,4);
            std::memcpy(packet.bytes.data()+4,magnitudes,n*4);
            packet.header.type=MotionBlock;packet.header.length=4+n*4;packet.header.sequence=0;
            if(xQueueSend(commands,&packet,0)!=pdTRUE){++rx_drops;}
        }
        index+=n;
    }
}
void load_task(void*){
    for(;;){
        const uint32_t busy=load_percent.load();
        int64_t end=esp_timer_get_time()+busy*100;
        while(esp_timer_get_time()<end){asm volatile("nop");}
        vTaskDelay(pdMS_TO_TICKS(10-(busy+9)/10));
    }
}
}
extern "C" void app_main(){
    esp_log_level_set("*",ESP_LOG_NONE);
    uart_config_t uart{};uart.baud_rate=115200;uart.data_bits=UART_DATA_8_BITS;
    uart.parity=UART_PARITY_DISABLE;uart.stop_bits=UART_STOP_BITS_1;uart.flow_ctrl=UART_HW_FLOWCTRL_DISABLE;
    uart.source_clk=UART_SCLK_DEFAULT;
    ESP_ERROR_CHECK(uart_param_config(Port,&uart));
    ESP_ERROR_CHECK(uart_set_pin(Port,43,44,UART_PIN_NO_CHANGE,UART_PIN_NO_CHANGE));
    ESP_ERROR_CHECK(uart_driver_install(Port,8192,4096,0,nullptr,0));
    for(auto pin:{GPIO_NUM_5,GPIO_NUM_6,GPIO_NUM_7}){gpio_reset_pin(pin);gpio_set_direction(pin,GPIO_MODE_OUTPUT);gpio_set_level(pin,0);}
    tx_lock=xSemaphoreCreateMutex();commands=xQueueCreate(4,sizeof(wire::Packet));
    inference_jobs=xQueueCreate(3,sizeof(InferenceJob));
    storage_jobs=xQueueCreate(StorageDepth,sizeof(StorageJob));uploads=xQueueCreate(1,sizeof(Upload));
    if(!flash.init()||!tx_lock||!commands||!inference_jobs||!storage_jobs||!uploads){esp_restart();}
    if(xTaskCreatePinnedToCore(receive_task,"input",4096,nullptr,7,nullptr,0)!=pdPASS||
       xTaskCreatePinnedToCore(processing_task,"trigger",8192,nullptr,6,nullptr,0)!=pdPASS||
       xTaskCreatePinnedToCore(inference_task,"inference",12288,nullptr,6,nullptr,1)!=pdPASS||
       xTaskCreatePinnedToCore(storage_task,"storage",8192,nullptr,5,nullptr,0)!=pdPASS||
       xTaskCreatePinnedToCore(upload_task,"upload",4096,nullptr,4,nullptr,0)!=pdPASS||
       xTaskCreatePinnedToCore(motion_task,"sensor",4096,nullptr,6,&sensor_handle,0)!=pdPASS||
       xTaskCreatePinnedToCore(load_task,"load",2048,nullptr,7,nullptr,1)!=pdPASS){esp_restart();}
    gpio_config_t gpio{};gpio.pin_bit_mask=1ull<<GPIO_NUM_4;gpio.mode=GPIO_MODE_INPUT;gpio.intr_type=GPIO_INTR_POSEDGE;
    gpio_config(&gpio);
    if(gpio_install_isr_service(ESP_INTR_FLAG_IRAM)==ESP_OK)gpio_isr_handler_add(GPIO_NUM_4,sensor_interrupt,nullptr);
}

