#pragma once
#include "../recorder_core.hpp"
#include "../feature_extractor.cpp"
#include "../firmware_assets/model_config.h"
#include <cmath>
inline std::array<int8_t,5> encode_clip(const Clip& clip){
    auto f=extract_features(clip);
    std::array<int8_t,5> result{};
    for(size_t i=0;i<f.size();++i){
        f[i]=static_cast<float>(double(f[i])-feature_mean[i]);
        f[i]=static_cast<float>(double(f[i])/feature_scale[i]);
        result[i]=static_cast<int8_t>(std::clamp(std::nearbyint(f[i]/input_scale+float(input_zero)),-128.f,127.f));
    }
    return result;
}
