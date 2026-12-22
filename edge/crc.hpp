#pragma once
#include <cstdint>
#include <cstddef>
class Crc32 {
    uint32_t state=0xffffffffu;
public:
    void update(const void* source, size_t length) {
        const auto* p=static_cast<const uint8_t*>(source);
        while(length--){
            state^=*p++;
            for(int i=0;i<8;i++) state=(state>>1)^(0xedb88320u & (0u-(state&1u)));
        }
    }
    uint32_t value()const{return ~state;}
};
inline uint32_t crc32(const void* source,size_t length){
    Crc32 c;c.update(source,length);return c.value();
}
