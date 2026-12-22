#pragma once
#include "../recorder_core.hpp"
#include "../firmware_assets/cnn_config.h"
#include <cmath>
inline std::array<int8_t,256> encode_cnn(const Clip& clip){
    std::array<int8_t,256> encoded{};
    for(size_t i=0;i<encoded.size();++i){
        double sum=0;
        for(size_t k=0;k<4;k++)sum+=clip[4*i+k];
        float mean=static_cast<float>(sum/4.0);
        float normalized=static_cast<float>((double(mean)-cnn_mean)/cnn_scale);
        encoded[i]=static_cast<int8_t>(std::clamp(std::nearbyint(normalized/cnn_input_scale+float(cnn_input_zero)),-128.f,127.f));
    }
    return encoded;
}
