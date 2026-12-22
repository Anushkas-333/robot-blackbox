#include "wire.hpp"
#include <iostream>
#include <iomanip>
int main(){
    wire::Packet p{};const uint32_t v=12345;
    wire::set(p,wire::Stats,42,&v,4);
    auto print=[](const void* a,size_t n){
        auto b=static_cast<const uint8_t*>(a);
        for(size_t i=0;i<n;++i)std::cout<<std::hex<<std::setfill('0')<<std::setw(2)<<int(b[i]);
    };
    print(&p.header,sizeof p.header);print(p.bytes.data(),p.header.length);std::cout<<"\n";
}
