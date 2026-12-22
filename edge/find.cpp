#include "detector.hpp"
#include "../feature_extractor.cpp"
#include <fstream>
#include <iostream>
#include <iomanip>
#include <vector>
int main(int argc,char** argv){
    if(argc<3) return 1;
    std::ifstream in(argv[1],std::ios::binary|std::ios::ate);
    if(!in || in.tellg()<=0 || in.tellg()%4) return 2;
    std::vector<float> s(size_t(in.tellg())/4);
    in.seekg(0); if(!in.read(reinterpret_cast<char*>(s.data()),s.size()*4))return 3;
    std::cout<<std::setprecision(9);
    for(int i=2;i<argc;++i){
        Detector d; Record e;
        std::string parameter=argv[i]; auto colon=parameter.find(':');
        float t=std::stof(parameter);
        int span=std::stoi(parameter.substr(colon+1));
        auto second=parameter.find(':',colon+1);
        float multiplier=second==std::string::npos?0:std::stof(parameter.substr(second+1));
        if(span<1||span>256||t<=0||multiplier<0)return 5;
        for(float x:s){
            if(!std::isfinite(x)) return 4;
            if(d.push(x,t,e,span,multiplier)){
                std::cout<<i-2<<" "<<e.id;
                for(float f:extract_features(e.samples))std::cout<<" "<<f;
                std::cout<<"\n";
            }
        }
    }
}
