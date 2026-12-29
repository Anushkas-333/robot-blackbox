// Feed complete recorded sessions through the firmware's actual trigger and
// check window boundaries and the quantized motion inputs against Python.
#include "detector.hpp"
#include "motion_features.hpp"
#include "../firmware_assets/motion_config.h"
#include <fstream>
#include <iostream>
#include <vector>
#include <cstring>

template<typename T>
bool take(std::ifstream& in,T& out){
    return bool(in.read(reinterpret_cast<char*>(&out),sizeof(T)));
}
int main(int argc,char** argv){
    if(argc!=2)return 1;
    std::ifstream in(argv[1],std::ios::binary);
    unsigned sessions=0, samples=0, triggers=0, inputs=0;
    uint32_t n, expected;
    while(in.peek()!=EOF){
        if(!take(in,n)||!take(in,expected)||n<1024||n>1000000)return 2;
        std::vector<float> m(n);
        if(!in.read(reinterpret_cast<char*>(m.data()),n*sizeof(float)))return 3;
        Detector detector;
        Record event;
        uint32_t found=0;
        for(uint32_t i=0;i<n;i++){
            if(!detector.push(m[i],.25f,event,8,5.f)) continue;
            uint32_t id;
            if(!take(in,id)||id!=uint32_t(event.id)||id<256||id+767!=i)return 4;
            if(std::memcmp(event.samples.data(),m.data()+id-256,sizeof(Clip))!=0)return 5;
            const auto f=motion_features(event.samples);
            for(size_t k=0;k<f.size();k++){
                int8_t ref;
                if(!take(in,ref))return 6;
                float z=float(double(f[k])-motion_mean[k]);
                z=float(double(z)/motion_scale[k]);
                int q=int(std::clamp(std::nearbyint(z/motion_input_scale+float(motion_input_zero)),-128.f,127.f));
                if(q!=int(ref))return 7;
                ++inputs;
            }
            ++found;
        }
        if(found!=expected)return 8;
        samples+=n;triggers+=found;++sessions;
    }
    std::cout<<sessions<<" sessions, "<<samples<<" samples, "<<triggers
             <<" matched event windows, "<<inputs<<" matched INT8 inputs\n";
    return !sessions||!triggers;
}
