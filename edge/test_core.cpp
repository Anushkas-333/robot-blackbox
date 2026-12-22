#include "detector.hpp"
#include "wire.hpp"
#include "journal.hpp"
#include "codec.hpp"
#include <cassert>
#include <iostream>
#include <vector>
#include <algorithm>
struct Flash:Journal::Storage {
    std::vector<uint8_t> bytes;
    long long remaining=-1;
    explicit Flash(size_t slots=4):bytes(slots*Journal::SlotBytes,0xff){}
    bool read(size_t p,void* out,size_t n)override{
        if(p>bytes.size() || n>bytes.size()-p)return false;
        std::memcpy(out,bytes.data()+p,n);return true;
    }
    bool write(size_t p,const void* in,size_t n)override{
        if(p>bytes.size() || n>bytes.size()-p)return false;
        auto a=static_cast<const uint8_t*>(in);
        for(size_t i=0;i<n;++i){
            if(remaining==0)return false;
            if((bytes[p+i]&a[i])!=a[i])return false;
            bytes[p+i]&=a[i];
            if(remaining>0)--remaining;
        }
        return true;
    }
    bool erase(size_t p,size_t n)override{
        if(p%4096 || n%4096 || p>bytes.size() || n>bytes.size()-p)return false;
        for(size_t i=0;i<n;i++){
            if(remaining==0)return false;
            bytes[p+i]=0xff;
            if(remaining>0)--remaining;
        }
        return true;
    }
    size_t size()const override{return bytes.size();}
};
int main(){
    assert(crc32("123456789",9)==0xcbf43926u);
    wire::Packet p{},q{};wire::Parser parser;
    const uint32_t value=12345;assert(wire::set(p,wire::Stats,42,&value,sizeof value));
    int decoded=0;
    auto send=[&](const wire::Packet& pkt){
        auto h=reinterpret_cast<const uint8_t*>(&pkt.header);
        for(size_t i=0;i<sizeof(pkt.header);i++)decoded+=parser.push(h[i],q);
        for(size_t i=0;i<pkt.header.length;i++)decoded+=parser.push(pkt.bytes[i],q);
    };
    parser.push('x',q);send(p);
    assert(decoded==1 && q.header.sequence==42 && wire::get<uint32_t>(q.bytes.data())==value);
    p.header.sequence++;send(p);assert(decoded==1 && parser.rejected==1);
    p.header.sequence--;send(p);assert(decoded==2);
    Detector detector;Record event{};int hits=0;
    for(int i=0;i<2200;i++){
        float v=i==300?3.f:0.f;
        if(detector.push(v,1.f,event)){
            assert(event.id==300 && event.samples[256]==3.f && event.samples[255]==0.f);
            hits++;
        }
    }
    assert(hits==1);
    detector.reset();hits=0;
    for(int i=0;i<1200;i++)if(detector.push(i==300?3.f:0.f,1.f,event))hits++;
    assert(hits==1);
    Flash initial;Journal j(initial);j.recover();
    Record first{},second{};
    first.id=1;first.arrival=100;first.score=-10;first.samples.fill(.25f);
    second.id=2;second.arrival=200;second.score=20;second.samples.fill(-.5f);
    uint32_t seq=0;assert(j.append(first,0,1000,0,&seq)&&seq==1);
    int interrupted=0;
    // Full erase, header, payload and commit, sampled across every boundary
    // including each byte of the commit word.
    const int total=8192+offsetof(Journal::Header,commit)+sizeof(Clip)+4;
    for(int cut=0;cut<=total;cut+=17){
        Flash sim=initial;sim.remaining=cut;Journal run(sim);run.recover();
        run.append(second);
        sim.remaining=-1;Journal reboot(sim);reboot.recover();Journal::Header h{};Clip payload{};
        assert(reboot.read_slot(0,h,payload)&&h.id==1&&payload==first.samples);
        if(reboot.read_slot(1,h,payload)){assert(h.id==2&&payload==second.samples);}
        ++interrupted;
    }
    for(int cut=total-4;cut<=total;cut++){
        Flash sim=initial;sim.remaining=cut;Journal run(sim);run.recover();run.append(second);
        sim.remaining=-1;Journal reboot(sim);reboot.recover();Journal::Header h{};Clip payload{};
        assert(reboot.read_slot(0,h,payload)&&h.id==1);
        assert(reboot.read_slot(1,h,payload)==(cut==total));
        ++interrupted;
    }
    assert(j.append(second));
    assert(j.select(2)==1 && j.select(0)==0);
    // Interrupted ACK must remain retryable.
    for(int cut=0;cut<=4;cut++){
        Flash sim=initial;sim.remaining=cut;Journal run(sim);run.recover();run.acknowledge(1);
        sim.remaining=-1;Journal reboot(sim);reboot.recover();
        assert(reboot.acknowledge(1));assert(reboot.header(0)->ack==Journal::Confirmed);
    }
    assert(j.append(first)&&j.append(second));assert(!j.append(first));
    assert(j.acknowledge(1));assert(j.append(first,0,1000,0,&seq)&&seq==5);
    Journal reboot(initial);reboot.recover();assert(reboot.header(0)->sequence==5);
    // A payload mutation invalidates the entire record.
    initial.bytes[Journal::PayloadOffset+7]^=1;reboot.recover();assert(!reboot.header(0));
    std::cout<<"Wire CRC and framing: PASS\nRing window and reset: PASS\n"
              <<"Journal simulated interruptions: "<<interrupted<<" PASS\n"
              <<"ACK retry, full protection, rotation and corruption: PASS\n";
}
