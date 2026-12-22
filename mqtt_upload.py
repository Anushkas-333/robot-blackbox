"""Reliable MQTT chunk receiver for the local wireless recorder experiment."""
import argparse,json,queue,struct,time
from pathlib import Path
from edge_transport import frame,Parser,Inbox,parse_record,DUMP,CONFIRM,ACK,ERROR,LIMIT
CHUNK=0x86
class ChunkAssembler:
    def __init__(self):
        self.sequence=None;self.chunks={}
    def add(self,data):
        if len(data)<=12:raise ValueError("Empty chunk")
        seq,offset,total=struct.unpack_from("<III",data)
        payload=data[12:]
        if total!=LIMIT or offset%512 or offset>=total or len(payload)!=min(512,total-offset):
            raise ValueError("Bad chunk offset or length")
        if self.sequence is not None and seq!=self.sequence:raise ValueError("Mixed record sequences")
        self.sequence=seq
        old=self.chunks.get(offset)
        if old is not None and old!=payload:raise ValueError("Conflicting duplicate chunk")
        self.chunks[offset]=payload
        if len(self.chunks)!=((total+511)//512):return None
        result=b"".join(self.chunks[i] for i in range(0,total,512))
        meta,_=parse_record(result)
        if meta["sequence"]!=seq:raise ValueError("Sequence mismatch")
        return result

class MqttReceiver:
    def __init__(self,host,session,port=1883):
        import paho.mqtt.client as mqtt
        import secrets
        self.incoming=queue.Queue();self.ready=__import__("threading").Event()
        self.cmd=f"blackbox/{session}/cmd";self.evt=f"blackbox/{session}/evt"
        self.sequence=secrets.randbelow(0x7fffffff)+1
        self.client=mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
        self.client.on_connect=self.on_connect
        self.client.on_subscribe=lambda client,userdata,mid,codes,properties:self.ready.set()
        self.client.on_disconnect=lambda *args:self.ready.clear()
        self.client.on_message=lambda client,userdata,message:self.incoming.put(message.payload)
        self.client.connect(host,port,30);self.client.loop_start()
        if not self.ready.wait(10):self.close();raise TimeoutError("Broker subscription failed")
    def on_connect(self,client,userdata,flags,reason_code,properties):
        if reason_code==0:client.subscribe(self.evt,qos=1)
    def close(self):
        self.client.disconnect();self.client.loop_stop()
    def request(self,kind,arg,timeout=20):
        if not self.ready.wait(timeout):raise TimeoutError("Disconnected from broker")
        self.sequence=(self.sequence+1)&0xffffffff
        request=self.sequence
        sent=self.client.publish(self.cmd,frame(kind,request,struct.pack("<I",arg)),qos=1)
        sent.wait_for_publish(timeout=5)
        if not sent.is_published():raise TimeoutError("MQTT command not published")
        assembler=ChunkAssembler();deadline=time.monotonic()+timeout
        while time.monotonic()<deadline:
            try:packet=self.incoming.get(timeout=max(.01,deadline-time.monotonic()))
            except queue.Empty:break
            decoded=Parser().feed(packet)
            if len(decoded)!=1:continue
            ty,seq,data=decoded[0]
            if seq!=request:continue
            if ty==ERROR:raise RuntimeError(data.decode("ascii",errors="replace"))
            if ty==ACK:return None
            if ty==CHUNK and kind==DUMP:
                record=assembler.add(data)
                if record is not None:return record
        raise TimeoutError("Record transfer interrupted; retry with the same journal intact")
def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--broker",default="127.0.0.1");p.add_argument("--port",type=int,default=1883);p.add_argument("--session",required=True)
    p.add_argument("--device",default="esp32s3");p.add_argument("--policy",choices=("fifo","peak","ai"),default="ai");p.add_argument("--limit",type=int,default=128)
    args=p.parse_args()
    inbox=Inbox("results/board/inbox",args.device)
    c=MqttReceiver(args.broker,args.session,args.port);received=0;t=time.monotonic()
    try:
        for _ in range(args.limit):
            data=c.request(DUMP,("fifo","peak","ai").index(args.policy))
            if data is None:break
            record,_=parse_record(data);path,new=inbox.store(data)
            c.request(CONFIRM,record["sequence"])
            received+=1
            print(f"Verified record {record['sequence']} ({'new' if new else 'duplicate'}), persisted {path}")
    finally:c.close()
    print(json.dumps(dict(records=received,payload_bytes=4096*received,elapsed_seconds=time.monotonic()-t),indent=2))
if __name__=="__main__":main()
