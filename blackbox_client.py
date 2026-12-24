"""ESP32 bench operations. No hardware is used unless a serial port is supplied."""
import argparse,csv,json,math,struct,time
from pathlib import Path
from edge_transport import *
FIX=Path("results/trial_validation/board_fixture")
OUT=Path("results/board")
def fixture(c,cnn=False):
    c.mode(0,1 if cnn else 0)
    raw=(FIX/"raw_clips.f32").read_bytes()
    inputs=(Path("results/cnn/reference_cnn_inputs.i8") if cnn else FIX/"reference_inputs.i8").read_bytes()
    count=256 if cnn else 5
    rows=[list(map(int,line.split())) for line in (FIX/"replay.txt").read_text().splitlines()]
    expected=set(map(int,((Path("results/cnn/expected_cnn_ids.txt") if cnn else FIX/"expected_ids.txt")).read_text().split()))
    cnn_scores=(Path("results/cnn/reference_cnn_scores.i8").read_bytes() if cnn else None)
    batch=-1;saved=[];score_rows=[];input_mismatches=0;score_mismatches=0
    def flush():
        nonlocal saved
        for kind,_,data in c.request(FLUSH,timeout=20):
            if kind!=SAVED:continue
            id_,score=struct.unpack_from("<ii",data)
            if data[8:]!=raw[4096*id_:4096*(id_+1)]:raise RuntimeError("Saved payload mismatch")
            saved.append(id_)
    for group,id_,reference,_ in rows:
        if group!=batch:
            if batch!=-1:flush()
            batch=group
        data=struct.pack("<I",id_)+raw[4096*id_:4096*(id_+1)]
        response=c.request(CLIP,data,timeout=15)
        reports=[b for kind,_,b in response if kind==SCORE]
        if len(reports)!=1:raise RuntimeError("Missing inference report")
        p=reports[0];idx,us,arena,n=struct.unpack_from("<IIII",p)
        if idx!=id_ or n!=count or len(p)!=16+n+3:raise RuntimeError("Inference shape mismatch")
        if p[16:16+n]!=inputs[count*id_:count*(id_+1)]:input_mismatches+=1
        scores=struct.unpack_from("<3b",p,16+n)
        if cnn and bytes(p[16+n:16+n+3])!=cnn_scores[id_*3:(id_+1)*3]:score_mismatches+=1
        elif not cnn and scores[0]!=reference:score_mismatches+=1
        score_rows.append(dict(id=id_,latency_us=us,arena_bytes=arena,score_collision=scores[0]))
    flush()
    truth={r[1] for r in rows if r[3]}
    output=dict(model="cnn" if cnn else "features",clips=len(rows),input_mismatches=input_mismatches,
                score_mismatches_vs_laptop=score_mismatches,retained=len(saved),
                retained_collisions=len(set(saved)&truth),matches_expected_ids=set(saved)==expected,
                payloads_verified=len(saved),saved_ids=saved,stats=c.stats())
    name="cnn" if cnn else "features"
    (OUT/f"{name}_fixture.json").write_text(json.dumps(output,indent=2))
    with (OUT/f"{name}_timing.csv").open("w",newline="") as f:
        w=csv.DictWriter(f,fieldnames=score_rows[0]);w.writeheader();w.writerows(score_rows)
    print(json.dumps(output,indent=2))
def stream(c,path,seconds=0,load=0,open_loop=False,cnn=False):
    import threading
    c.mode(1,1 if cnn else 0)
    data=Path(path).read_bytes()
    if len(data)%4:raise ValueError("Float32 data length invalid")
    if seconds:data=data[:seconds*4000]
    c.request(LOAD,struct.pack("<I",load))
    acks=set();errors=[];timings=[];blocks={}
    stop=threading.Event();reader=None
    def process(kind,seq,body):
        if kind==ACK:acks.add(seq)
        elif kind==ERROR:errors.append((seq,body.decode("ascii",errors="replace")))
        elif kind==SCORE and len(body)>=19:
            id_,us,arena,n=struct.unpack_from("<IIII",body)
            if len(body)==16+n+3:timings.append(dict(trigger_sample=id_,latency_us=us,arena_bytes=arena))
    def drain():
        while not stop.is_set():
            try: process(*c.read(timeout=.2))
            except TimeoutError:pass
    t0=time.monotonic();max_late=0.;sent=0
    if open_loop:
        reader=threading.Thread(target=drain,daemon=True);reader.start()
    try:
        for i in range(0,len(data)//4,64):
            sleep=t0+i/1000-time.monotonic()
            if sleep>0:time.sleep(sleep)
            max_late=max(max_late,time.monotonic()-(t0+i/1000))
            payload=struct.pack("<I",i)+data[4*i:4*(i+64)]
            if open_loop:
                c.seq=(c.seq+1)&0xffffffff
                c.port.write(frame(STREAM,c.seq,payload));c.port.flush()
            else:
                for item in c.request(STREAM,payload,timeout=5):process(*item)
            blocks[c.seq]=i
            sent+=1
        elapsed=time.monotonic()-t0
        # Drain event reports and finish queued flash writes.
        time.sleep(2)
    finally:
        if reader:
            stop.set();reader.join(timeout=2)
            if reader.is_alive():raise RuntimeError("Serial reader did not stop")
        c.request(LOAD,struct.pack("<I",0))
    summary=dict(samples=len(data)//4,elapsed_seconds=elapsed,nominal_duration_seconds=len(data)/4000,
                 max_send_lateness_ms=max_late*1000,nominal_load=load,open_loop=open_loop,
                 blocks_sent=sent,blocks_acknowledged=len(acks.intersection(blocks)),transport_errors=errors,
                 unacknowledged_start_samples=[i for seq,i in blocks.items() if seq not in acks],
                 event_inference_reports=len(timings),stats=c.stats())
    stem=f"stream_{'cnn' if cnn else 'features'}_{'open' if open_loop else 'ack'}_load_{load}"
    (OUT/(stem+".json")).write_text(json.dumps(summary,indent=2))
    with (OUT/(stem+"_timing.csv")).open("w",newline="") as f:
        w=csv.DictWriter(f,fieldnames=("trigger_sample","latency_us","arena_bytes"));w.writeheader();w.writerows(timings)
    print(json.dumps(summary,indent=2))
def collect(c,path,seconds):
    c.mode(2);path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    deadline=time.monotonic()+seconds;count=0;last=None;gaps=0
    with path.open("x",newline="") as f:
        w=csv.writer(f);w.writerow(("sample_index","ax_g","ay_g","az_g","magnitude_g"))
        try:
            while time.monotonic()<deadline:
                try:kind,_,data=c.read(timeout=1)
                except TimeoutError:continue
                if kind!=RAW_MOTION or len(data)<10 or (len(data)-4)%6:continue
                index=struct.unpack_from("<I",data)[0]
                if last is not None and index!=last+1:gaps+=1
                for k,axes in enumerate(struct.iter_unpack("<hhh",data[4:])):
                    x,y,z=(v/4096 for v in axes);last=index+k
                    w.writerow((last,x,y,z,math.sqrt(x*x+y*y+z*z)));count+=1
        finally:c.mode(0)
    print(f"Saved {count} physical samples and {gaps} discontinuities to {path}")
def fetch(c,device,policy,limit):
    inbox=Inbox(OUT/"inbox",device);n=0;t0=time.monotonic()
    for _ in range(limit):
        reply=c.request(DUMP,struct.pack("<I",policy),terminal=(ACK,INVENTORY),timeout=15)[-1]
        if reply[0]==ACK:break
        data=reply[2];meta,_=parse_record(data)
        path,new=inbox.store(data)
        c.request(CONFIRM,struct.pack("<I",meta["sequence"]))
        print(f"Record {meta['sequence']} verified {'and saved' if new else 'duplicate'}: {path}")
        n+=1
    print(json.dumps(dict(records_received=n,payload_bytes=n*4096,seconds=time.monotonic()-t0),indent=2))
def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port",required=True);parser.add_argument("--device",default="esp32s3")
    sub=parser.add_subparsers(dest="command",required=True)
    p=sub.add_parser("fixture");p.add_argument("--cnn",action="store_true")
    p=sub.add_parser("stream");p.add_argument("path");p.add_argument("--seconds",type=int,default=0);p.add_argument("--load",type=int,choices=(0,25,50,75),default=0);p.add_argument("--open-loop",action="store_true");p.add_argument("--cnn",action="store_true")
    p=sub.add_parser("collect");p.add_argument("path");p.add_argument("--seconds",type=int,default=30)
    p=sub.add_parser("fetch");p.add_argument("--policy",choices=("fifo","peak","ai"),default="ai");p.add_argument("--limit",type=int,default=128)
    p=sub.add_parser("motion");p.add_argument("--trained",action="store_true")
    sub.add_parser("stats")
    p=sub.add_parser("wifi");p.add_argument("--broker",required=True);p.add_argument("--session",required=True)
    p=sub.add_parser("load");p.add_argument("percent",type=int,choices=(0,25,50,75))
    args=parser.parse_args()
    import serial
    OUT.mkdir(exist_ok=True,parents=True)
    port=serial.Serial(baudrate=115200,timeout=.05,write_timeout=3)
    port.port=args.port;port.dtr=False;port.rts=False
    with port:
        time.sleep(1.5);port.reset_input_buffer();c=Client(port)
        if args.command=="fixture":fixture(c,args.cnn)
        elif args.command=="stream":stream(c,args.path,args.seconds,args.load,args.open_loop,args.cnn)
        elif args.command=="collect":collect(c,args.path,args.seconds)
        elif args.command=="fetch":fetch(c,args.device,("fifo","peak","ai").index(args.policy),args.limit)
        elif args.command=="motion":c.mode(3,2 if args.trained else 0)
        elif args.command=="wifi":
            from getpass import getpass
            def field(value,capacity):
                raw=value.encode("utf8")
                if len(raw)>=capacity or b"\x00" in raw:raise ValueError("Wi-Fi setting too long or invalid")
                return raw.ljust(capacity,b"\x00")
            ssid=input("Hotspot SSID: ");password=getpass("Hotspot password: ")
            config=field(ssid,33)+field(password,65)+field("mqtt://"+args.broker,128)+field(args.session,64)
            c.request(9,config,timeout=20);print("Wi-Fi startup requested. Check the local broker for connection.")
        elif args.command=="load":c.request(LOAD,struct.pack("<I",args.percent))
        else:print(json.dumps(c.stats(),indent=2))
if __name__=="__main__":main()



