"""Binary serial protocol and durable receive-side incident inbox."""
import json
import os
from pathlib import Path
import re
import struct
import time
import zlib
MAGIC=b"RBX1"
HEADER=struct.Struct("<4sHHII")
LIMIT=4160
CLIP,FLUSH,STREAM,MODE,DUMP,STATS,CONFIRM,LOAD=range(1,9)
ACK,SCORE,SAVED,STATUS,RAW_MOTION,INVENTORY=range(0x80,0x86)
ERROR=0xff
JHEADER=struct.Struct("<9Ii6I")
JMAGIC=0x33425852
COMMIT=0x1234abce
CONFIRMED=0x7921c006
STATS_FIELDS=("received","bad_frames","rx_drops","missing_samples","detected","inferred",
              "inference_errors","storage_drops","committed","storage_errors","sensor_errors",
              "sensor_overflows","upload_errors","arena_used","arena_allocated","last_inference_us",
              "max_inference_us","free_heap","minimum_free_heap","free_internal_heap","nominal_load_percent","abandoned_windows","psram_total","psram_free","wifi_connected","inference_queue_drops")
def frame(kind,sequence,payload=b""):
    if not 0<=kind<=65535 or not 0<=sequence<=0xffffffff or len(payload)>LIMIT:
        raise ValueError("Invalid frame metadata")
    prefix=struct.pack("<4sHHI",MAGIC,kind,len(payload),sequence)
    return prefix+struct.pack("<I",zlib.crc32(prefix+payload))+payload
class Parser:
    def __init__(self):
        self.buffer=bytearray()
        self.rejected=0
    def feed(self,chunk):
        self.buffer.extend(chunk)
        result=[]
        while True:
            at=self.buffer.find(MAGIC)
            if at<0:
                del self.buffer[:-3]
                break
            if at:del self.buffer[:at]
            if len(self.buffer)<HEADER.size:break
            _,kind,length,seq,check=HEADER.unpack_from(self.buffer)
            if length>LIMIT:
                self.rejected+=1;del self.buffer[0];continue
            end=HEADER.size+length
            if len(self.buffer)<end:break
            payload=bytes(self.buffer[HEADER.size:end])
            if zlib.crc32(self.buffer[:12]+payload)!=check:
                self.rejected+=1;del self.buffer[0];continue
            result.append((kind,seq,payload))
            del self.buffer[:end]
        return result
    def expire(self):
        self.buffer.clear()

def parse_record(data):
    if len(data)!=JHEADER.size+4096:raise ValueError("Incident length mismatch")
    h=JHEADER.unpack_from(data)
    magic,version,seq,id_,tick,source,rate,missing,count,score,n,checksum,commit,ack,_,_=h
    waveform=data[JHEADER.size:]
    if (magic!=JMAGIC or version!=1 or commit!=COMMIT or count!=1024 or n!=4096 or
        source not in (0,1,2,3) or rate==0 or missing>count or not -128<=score<=127 or
        zlib.crc32(data[:44]+waveform)!=checksum):
        raise ValueError("Invalid incident header, commit or payload CRC")
    return dict(sequence=seq,id=id_,tick_ms=tick,source=("torque","motion","torque","motion")[source],priority_model=("five-feature INT8","motion change heuristic","CNN INT8","motion INT8")[source],
                sample_rate=rate,missing=missing,count=count,score=score,checksum=checksum,
                acknowledged=ack==CONFIRMED),waveform

class Inbox:
    def __init__(self,path,device="esp32s3"):
        if not re.fullmatch(r"[A-Za-z0-9_-]+",device):raise ValueError("Invalid device identifier")
        self.path=Path(path)/device;self.path.mkdir(parents=True,exist_ok=True)
    def store(self,data):
        meta,payload=parse_record(data)
        target=self.path/f"{meta['sequence']:010}.rbx"
        if target.exists():
            old,old_payload=parse_record(target.read_bytes())
            if old["checksum"]!=meta["checksum"] or old_payload!=payload:
                raise ValueError("Record sequence reused with different content")
            return target,False
        tmp=target.with_suffix(".pending")
        with tmp.open("wb") as f:
            f.write(data);f.flush();os.fsync(f.fileno())
        os.replace(tmp,target)
        return target,True

class Client:
    def __init__(self,serial_port):
        self.port=serial_port;self.parser=Parser();self.seq=0;self.pending=[]
    def read(self,timeout=8):
        deadline=time.monotonic()+timeout
        while time.monotonic()<deadline:
            if self.pending:return self.pending.pop(0)
            self.pending.extend(self.parser.feed(self.port.read(max(1,min(8192,self.port.in_waiting)))))
        self.parser.expire()
        raise TimeoutError("No complete frame")
    def request(self,kind,payload=b"",terminal=(ACK,),timeout=10):
        self.seq=(self.seq+1)&0xffffffff
        if not self.seq:self.seq=1
        self.port.write(frame(kind,self.seq,payload));self.port.flush()
        deadline=time.monotonic()+timeout
        result=[]
        while time.monotonic()<deadline:
            item=self.read(max(.05,deadline-time.monotonic()))
            ty,seq,body=item
            if seq!=self.seq:continue
            if ty==ERROR:raise RuntimeError(body.decode("ascii",errors="replace"))
            result.append(item)
            if ty in terminal:return result
        raise TimeoutError(f"Response missing for command {kind}")
    def mode(self,mode,model=0):self.request(MODE,struct.pack("<II",mode,model))
    def stats(self):
        data=self.request(STATS,terminal=(STATUS,))[-1][2]
        if len(data)!=4*len(STATS_FIELDS):raise ValueError("Unexpected status")
        return dict(zip(STATS_FIELDS,struct.unpack(f"<{len(STATS_FIELDS)}I",data)))


