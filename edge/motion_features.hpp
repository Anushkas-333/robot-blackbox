#pragma once
#include "../recorder_core.hpp"
#include <cmath>

// Match motion_dataset.features(temporal=True). No temporary waveform on the
// task stack. Delta i is abs(signal[i+1] - signal[i]) in both implementations.
inline std::array<float,8> motion_features(const Clip& signal) {
    static_assert(Samples == 1024);
    double mean=0;
    for(float v:signal)mean+=v;
    mean/=Samples;
    double energy=0, change_energy=0, total=0, peak=0;
    double onset=0, before=0, tail=0, block=0, strongest=0;
    for(size_t i=0;i<Samples;i++){
        double centered=double(signal[i])-mean;
        energy+=centered*centered;
        if(i+1==Samples)break;
        double change=std::abs(double(signal[i+1])-double(signal[i]));
        total+=change;
        peak=std::max(peak,change);
        change_energy+=change*change;
        if(i>=240 && i<305)onset+=change;
        if(i<224)before+=change;
        if(i>=340 && i<620)tail+=change;
        block+=change;
        if((i+1)%25==0 || i+2==Samples){
            strongest=std::max(strongest,block);
            block=0;
        }
    }
    total=std::max(total,1.e-9);
    return {float(std::log1p(100*std::sqrt(energy/Samples))),float(std::log1p(10*peak)),
            float(change_energy/std::max(energy,1.e-9)),float(onset/total),
            float(before/total),float(tail/total),float(strongest/total),float(peak/total)};
}
