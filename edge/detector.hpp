#pragma once
#include "../recorder_core.hpp"
#include <cmath>

// Causal window capture. Estimate background change using only samples already seen.
class Detector {
    Clip ring{};
    int n=0, trigger=-1, ready=256;
    float background=0;
public:
    void reset(){ n=0; trigger=-1; ready=256; background=0; }
    bool active() const {return trigger>=0;}
    bool push(float v, float threshold, Record& out, int span=8, float multiplier=0) {
        if(!std::isfinite(v) || span<1 || span>256){ reset(); return false; }
        const int i=n++;
        const float difference=i>=span ? std::abs(v-ring[(i-span)%Samples]) : 0.f;
        const float limit=std::max(threshold, multiplier*background);
        if(i>=ready && trigger<0 && difference>=limit){
            trigger=i;
            ready=i+1000;
        }
        if(trigger<0 && i>=span) background+=0.002f*(difference-background);
        ring[i%Samples]=v;
        if(trigger<0 || i!=trigger+767) return false;
        out.id=trigger;
        for(size_t j=0;j<Samples;++j) out.samples[j]=ring[(n+j)%Samples];
        trigger=-1;
        return true;
    }
};
