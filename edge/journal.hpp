#pragma once
#include "../recorder_core.hpp"
#include "crc.hpp"
#include <cstring>
#include <cmath>
#include <limits>

class Journal {
public:
    static constexpr size_t SlotBytes=8192, PayloadOffset=64, MaxSlots=128;
    static constexpr uint32_t Magic=0x33425852, Committed=0x1234abceu, Confirmed=0x7921c006u;
    struct Header {
        uint32_t magic,version,sequence,id,tick,mode,rate,missing,count;
        int32_t score;
        uint32_t payload_bytes,checksum,commit,ack,reserved0,reserved1;
    };
    static_assert(sizeof(Header)==PayloadOffset);
    struct Storage {
        virtual ~Storage()=default;
        virtual bool read(size_t offset,void* out,size_t n)=0;
        virtual bool write(size_t offset,const void* in,size_t n)=0;
        virtual bool erase(size_t offset,size_t n)=0;
        virtual size_t size() const=0;
    };
    explicit Journal(Storage& storage):disk(storage){}
    size_t slots() const { return std::min(MaxSlots,disk.size()/SlotBytes); }
    bool read_slot(size_t slot,Header& h,Clip& samples){
        if(slot>=slots())return false;
        const size_t base=slot*SlotBytes;
        if(!disk.read(base,&h,sizeof h) || h.magic!=Magic || h.version!=1 ||
           h.commit!=Committed || h.mode>3 || h.score<-128 || h.score>127 ||
           h.count!=Samples || h.payload_bytes!=sizeof samples ||
           !disk.read(base+PayloadOffset,samples.data(),sizeof samples))return false;
        return checksum(h,samples)==h.checksum;
    }
    void recover(){
        highest=0;next=0;
        for(size_t i=0;i<slots();i++){
            Header h{};
            entries[i]={};
            if(read_slot(i,h,scratch)){
                entries[i]={h,true};
                if(h.sequence>highest){highest=h.sequence;next=(i+1)%slots();}
            }
        }
    }
    const Header* header(size_t i)const{
        return i<slots()&&entries[i].valid?&entries[i].h:nullptr;
    }
    bool append(const Record& record,uint32_t mode=0,uint32_t rate=1000,uint32_t missing=0,
                uint32_t* sequence=nullptr) {
        if(slots()<2 || record.id<0 || mode>3 || rate==0 || missing>Samples ||
           highest==std::numeric_limits<uint32_t>::max())return false;
        size_t victim=slots();
        for(size_t k=0;k<slots();k++){
            const size_t i=(next+k)%slots();
            if(!entries[i].valid){victim=i;break;}
        }
        if(victim==slots()){
            // Reclaim only an acknowledged record. Keep the most recent sequence
            // so interrupted erases cannot cause a sequence number to be reused.
            uint32_t oldest=highest;
            for(size_t i=0;i<slots();i++){
                const auto& h=entries[i].h;
                if(h.ack==Confirmed && h.sequence<oldest){oldest=h.sequence;victim=i;}
            }
        }
        if(victim==slots())return false; // explicit full, all older records unsent
        Header h{Magic,1,highest+1,uint32_t(record.id),uint32_t(record.arrival),
                 mode,rate,missing,Samples,record.score,sizeof(Clip),0,0xffffffffu,
                 0xffffffffu,0xffffffffu,0xffffffffu};
        h.checksum=checksum(h,record.samples);
        const size_t base=victim*SlotBytes;
        entries[victim]={};
        if(!disk.erase(base,SlotBytes)||
           !disk.write(base,&h,offsetof(Header,commit))||
           !disk.write(base+PayloadOffset,record.samples.data(),sizeof record.samples)){
            recover();return false;
        }
        Header check{};
        if(!disk.read(base,&check,sizeof check)||
           !disk.read(base+PayloadOffset,scratch.data(),sizeof scratch)||
           std::memcmp(&check,&h,sizeof h)!=0 || checksum(check,scratch)!=h.checksum){
            recover();return false;
        }
        const uint32_t commit=Committed;
        if(!disk.write(base+offsetof(Header,commit),&commit,sizeof commit)){
            recover();return false;
        }
        h.commit=commit;
        entries[victim]={h,true};highest=h.sequence;next=(victim+1)%slots();
        if(sequence)*sequence=h.sequence;
        return true;
    }
    bool acknowledge(uint32_t sequence){
        for(size_t i=0;i<slots();i++){
            auto& e=entries[i];
            if(!e.valid || e.h.sequence!=sequence)continue;
            if(e.h.ack==Confirmed)return true;
            const uint32_t marker=Confirmed;
            if(!disk.write(i*SlotBytes+offsetof(Header,ack),&marker,sizeof marker))return false;
            uint32_t check=0;
            if(!disk.read(i*SlotBytes+offsetof(Header,ack),&check,sizeof check)||check!=marker)return false;
            e.h.ack=marker;return true;
        }
        return false;
    }
    // Return an outstanding slot by oldest arrival, largest torque change or AI score.
    size_t select(unsigned policy){
        size_t best=slots();float best_peak=-1;
        for(size_t i=0;i<slots();i++){
            const auto* h=header(i);
            if(!h||h->ack==Confirmed)continue;
            float peak=0;
            if(policy==1){
                Header verified{};
                if(!read_slot(i,verified,scratch))continue;
                for(size_t j=1;j<Samples;j++)peak=std::max(peak,std::abs(scratch[j]-scratch[j-1]));
            }
            if(best==slots()){best=i;best_peak=peak;continue;}
            const auto& previous=entries[best].h;
            bool better=policy==2 ? h->score>previous.score :
                        policy==1 ? peak>best_peak : h->sequence<previous.sequence;
            bool tie=policy==2 ? h->score==previous.score :
                     policy==1 ? peak==best_peak : false;
            if(better || (tie && h->sequence<previous.sequence)){best=i;best_peak=peak;}
        }
        return best;
    }
private:
    static uint32_t checksum(const Header& h,const Clip& clip) {
        Crc32 crc;crc.update(&h,offsetof(Header,checksum));
        crc.update(clip.data(),sizeof clip);return crc.value();
    }
    struct Entry{Header h{};bool valid=false;};
    Storage& disk;
    std::array<Entry,MaxSlots> entries{};
    Clip scratch{};
    uint32_t highest=0;
    size_t next=0;
};

