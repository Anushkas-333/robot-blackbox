#include "cnn_preprocess.hpp"
#include <fstream>
#include <iostream>
int main(){
    std::ifstream clips("results/cnn/reference_cnn_clips.f32",std::ios::binary);
    std::ifstream inputs("results/cnn/reference_cnn_inputs.i8",std::ios::binary);
    if(!clips||!inputs)return 2;
    Clip clip;std::array<int8_t,256> expected{};
    size_t tested=0,mismatches=0,values=0,maxdiff=0;
    while(clips.read(reinterpret_cast<char*>(clip.data()),sizeof clip)){
        if(!inputs.read(reinterpret_cast<char*>(expected.data()),sizeof expected))return 3;
        const auto actual=encode_cnn(clip);
        bool mismatch=false;
        for(size_t i=0;i<expected.size();++i){
            size_t delta=size_t(std::abs(int(expected[i])-int(actual[i])));
            if(delta){++values;mismatch=true;maxdiff=std::max(maxdiff,delta);}
        }
        ++tested;if(mismatch)++mismatches;
    }
    if(clips.gcount()!=0||inputs.peek()!=EOF)return 4;
    std::cout<<"CNN windows: "<<tested<<" input values: "<<tested*256<<
        " differing windows: "<<mismatches<<" differing inputs: "<<values<<" maximum integer difference: "<<maxdiff<<"\n";
    return values?1:0;
}
