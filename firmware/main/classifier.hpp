#pragma once
#include "edge/codec.hpp"
#include "edge/cnn_preprocess.hpp"
#include "firmware_assets/model_data.h"
#include "firmware_assets/cnn_model.h"
#include "tensorflow/lite/micro/micro_interpreter.h"
#include "tensorflow/lite/micro/micro_mutable_op_resolver.h"
#include "tensorflow/lite/micro/schema/schema_generated.h"
#include "esp_heap_caps.h"
#include <new>
#if __has_include("firmware_assets/motion_model.h")
#include "firmware_assets/motion_model.h"
#include "firmware_assets/motion_config.h"
#include "edge/motion_features.hpp"
#define BLACKBOX_MOTION_MODEL 1
#endif
class Classifier {
    tflite::MicroMutableOpResolver<4> resolver;
    tflite::MicroInterpreter* interpreter=nullptr;
    uint8_t* arena=nullptr;
    static constexpr size_t BaseArena=16*1024, CnnArena=40*1024;
    unsigned choice=0;
    bool registered=false;
public:
    size_t allocated=0;
    bool begin(unsigned model){
        if(model>2)return false;
#ifndef BLACKBOX_MOTION_MODEL
        if(model==2)return false;
#endif
        if(interpreter && model==choice)return true;
        delete interpreter;interpreter=nullptr;
        if(arena){heap_caps_free(arena);arena=nullptr;}
        allocated=0;
        if(!registered){
            if(resolver.AddFullyConnected()!=kTfLiteOk||resolver.AddSoftmax()!=kTfLiteOk||
               resolver.AddConv2D()!=kTfLiteOk||resolver.AddMean()!=kTfLiteOk)return false;
            registered=true;
        }
        const uint8_t* data=model==1?cnn_data:model_data;
#ifdef BLACKBOX_MOTION_MODEL
        if(model==2)data=motion_data;
#endif
        allocated=model==1?CnnArena:BaseArena;
        arena=static_cast<uint8_t*>(heap_caps_malloc(allocated,MALLOC_CAP_INTERNAL|MALLOC_CAP_8BIT));
        if(!arena){allocated=0;return false;}
        interpreter=new(std::nothrow) tflite::MicroInterpreter(tflite::GetModel(data),resolver,arena,allocated);
        if(!interpreter||interpreter->AllocateTensors()!=kTfLiteOk){
            delete interpreter;interpreter=nullptr;heap_caps_free(arena);arena=nullptr;allocated=0;return false;
        }
        choice=model;return true;
    }
    size_t used()const{return interpreter?interpreter->arena_used_bytes():0;}
    bool evaluate(const Clip& clip,int8_t* input,size_t& count,int8_t scores[3]){
        if(!interpreter)return false;
        if(choice==1){
            auto encoded=encode_cnn(clip);count=encoded.size();std::memcpy(input,encoded.data(),count);
        }else if(choice==0){
            auto encoded=encode_clip(clip);count=encoded.size();std::memcpy(input,encoded.data(),count);
        }
#ifdef BLACKBOX_MOTION_MODEL
        else {
#ifdef BLACKBOX_TEMPORAL
            auto features=motion_features(clip);
#else
            auto features=extract_features(clip);
#endif
            static_assert(sizeof(motion_mean)/sizeof(double)==std::tuple_size<decltype(features)>::value);
            static_assert(sizeof(motion_scale)==sizeof(motion_mean));
            count=features.size();
            for(size_t i=0;i<count;i++){
                float normalized=static_cast<float>(double(features[i])-motion_mean[i]);
                normalized=static_cast<float>(double(normalized)/motion_scale[i]);
                input[i]=static_cast<int8_t>(std::clamp(std::nearbyint(normalized/motion_input_scale+float(motion_input_zero)),-128.f,127.f));
            }
        }
#endif
        TfLiteTensor* tensor=interpreter->input(0);
        if(tensor->type!=kTfLiteInt8||tensor->bytes!=count)return false;
        std::memcpy(tensor->data.int8,input,count);
        if(interpreter->Invoke()!=kTfLiteOk)return false;
        auto* out=interpreter->output(0);
        if(out->type!=kTfLiteInt8||out->bytes!=3)return false;
        std::memcpy(scores,out->data.int8,3);return true;
    }
};

