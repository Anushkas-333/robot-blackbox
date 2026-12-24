#pragma once
#include "crc.hpp"
#include <array>
#include <cstring>
namespace wire {
constexpr uint32_t Magic=0x31584252u; // RBX1 little endian
constexpr size_t Limit=4160;
enum Type:uint16_t {
    ClipInput=1,Flush=2,Stream=3,Mode=4,Dump=5,Stats=6,Confirm=7,
    Query=8,Wifi=9,NetworkQuery=10, Ack=0x80,Score=0x81,Saved=0x82,Status=0x83,RawMotion=0x84,
    Inventory=0x85,Chunk=0x86,NetworkStatus=0x87,Error=0xff
};
struct Header{uint32_t magic;uint16_t type,length;uint32_t sequence,crc;};
static_assert(sizeof(Header)==16);
struct Packet{Header header{};std::array<uint8_t,Limit> bytes{};};
inline uint32_t checksum(const Packet& p){
    Crc32 crc;crc.update(&p.header,offsetof(Header,crc));
    crc.update(p.bytes.data(),p.header.length);return crc.value();
}
inline bool valid(const Packet& p){
    return p.header.magic==Magic && p.header.length<=Limit && checksum(p)==p.header.crc;
}
inline bool set(Packet& p,Type type,uint32_t seq,const void* src,size_t size){
    if(size>Limit || (size && !src))return false;
    p.header={Magic,uint16_t(type),uint16_t(size),seq,0};
    if(size)std::memcpy(p.bytes.data(),src,size);
    p.header.crc=checksum(p);return true;
}
// Call with received bytes. Reset on transport timeout or disconnect.
class Parser {
    size_t count=0;
    uint32_t shift=0;
public:
    uint32_t rejected=0;
    void reset(){count=0;shift=0;}
    bool push(uint8_t value,Packet& packet) {
        if(count<4){
            shift=(shift>>8)|(uint32_t(value)<<24);
            if(shift==Magic){packet.header.magic=Magic;count=4;}
            return false;
        }
        if(count<sizeof(Header)){
            reinterpret_cast<uint8_t*>(&packet.header)[count++]=value;
            if(count<sizeof(Header))return false;
            if(packet.header.length>Limit){++rejected;reset();return false;}
        } else {
            packet.bytes[count++-sizeof(Header)]=value;
        }
        if(count!=sizeof(Header)+packet.header.length)return false;
        const bool ok=valid(packet);
        if(!ok)++rejected;
        reset();return ok;
    }
};
template<class T> inline T get(const uint8_t* p){T value{};std::memcpy(&value,p,sizeof value);return value;}
}
