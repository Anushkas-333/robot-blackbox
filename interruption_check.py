"""Verify a partial second payload and recover the first with the usual firmware."""
import json
import struct
import sys
import time
from pathlib import Path
import serial
from edge_transport import Client, STREAM, JHEADER, JMAGIC, COMMIT, parse_record, Inbox, CONFIRM
from board_replay_check import peek,check

out=Path("results/board/interruption")
source=Path("results/board/collision-03-15-12-53.f32").read_bytes()
first,second=6043,10563

def exercise(client,port):
    check(peek(client) is None,"Pending records exist")
    client.mode(1,0)
    # Stop one sample before the second completion and check the first record.
    end=second+767
    for i in range(0,end,64):
        data=source[4*i:4*min(i+64,end)]
        client.request(STREAM,struct.pack("<I",i)+data)
        if i==7040:
            time.sleep(.5)
            check(client.stats()["committed"]==1,"Expected one successful write")
    data=peek(client)
    m,b=parse_record(data)
    check(m["id"]==first and b==source[4*(first-256):4*(first+768)],"First record differs")
    (out/"pending.rbx").write_bytes(data)
    print("First saved sequence",m["sequence"],flush=True)
    client.request(STREAM,struct.pack("<I",end)+source[4*end:4*(end+1)])
    time.sleep(3)
    boot=port.read(port.in_waiting)
    (out/"bench-reset.log").write_bytes(boot)
    check(b"RBX_TEST_HALF_PAYLOAD_WRITTEN" in boot,"No diagnostic reset marker")
    fresh=Client(port)
    check(fresh.stats()["committed"]==0 and peek(fresh)==data,"Post-reset evidence changed")
    print("Reset after 2048 bytes and preservation of first record verified.")

def verify(client):
    committed=(out/"pending.rbx").read_bytes()
    m,b=parse_record(committed)
    raw=(out/"incomplete-slot.bin").read_bytes()
    h=JHEADER.unpack_from(raw)
    check(h[0]==JMAGIC and h[2]==m["sequence"]+1 and h[3]==second,"Unexpected incomplete slot")
    check(h[12]==0xffffffff and h[12]!=COMMIT,"Unexpected commit marker")
    check(raw[64:2112]==source[4*(second-256):4*(second+256)],"Unexpected payload prefix")
    check(raw[2112:4160]==b"\xff"*2048,"Second half is not erased")
    check(peek(client)==committed,"Missing intact record after restoring normal firmware")
    path,_=Inbox("results/board/inbox").store(committed)
    check(path.read_bytes()==committed,"Local verification failed")
    client.request(CONFIRM,struct.pack("<I",m["sequence"]))
    check(peek(client) is None,"Incomplete record was visible to the receiver")
    result=dict(test="controlled software restart after partial write",physical_power_cut=False,
        recovered=m["sequence"],discarded_uncommitted=h[2],verified_payload_prefix=2048,
        erased_tail=2048,marker="0xffffffff",restored_queue_empty=True,passed=True)
    (out/"audit.json").write_text(json.dumps(result,indent=2))
    print(result)

if __name__=="__main__":
    port=serial.Serial(baudrate=115200,timeout=.05,write_timeout=3)
    port.port=sys.argv[1]
    port.dtr=port.rts=False
    with port:
        time.sleep(2)
        port.reset_input_buffer()
        client=Client(port)
        if sys.argv[2]=="exercise":exercise(client,port)
        elif sys.argv[2]=="verify":verify(client)
        elif sys.argv[2]=="preflight":
            check(peek(client) is None and not client.stats()["wifi_connected"],"Busy board")
        else:raise SystemExit("Choose preflight, exercise or verify")
