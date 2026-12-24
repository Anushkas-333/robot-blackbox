"""Disconnect the real local broker after a partial transfer from a simulated board."""
import contextlib
import queue
import socket
import struct
import tempfile
import threading
from pathlib import Path

import paho.mqtt.client as mqtt

from edge_transport import ACK, CONFIRM, DUMP, Inbox, Parser, frame, parse_record
from mqtt_upload import CHUNK, MqttReceiver
from test_transport import sample_record
from wireless_check import broker


def main():
    host = "127.0.0.1"
    with socket.socket() as sock:
        sock.bind((host,0))
        port=sock.getsockname()[1]
    ready=threading.Event()
    disconnected=threading.Event()
    confirms=queue.Queue()
    attempts=[]
    dev=mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
    session="local-restart"
    topic="blackbox/"+session
    path=Path("results/board/interruption/pending.rbx")
    data=path.read_bytes() if path.is_file() else sample_record(42)
    sequence=parse_record(data)[0]["sequence"]

    def respond(c,user,msg):
        for kind,seq,payload in Parser().feed(msg.payload):
            if kind==CONFIRM:
                confirms.put(struct.unpack("<I",payload)[0])
                c.publish(topic+"/evt",frame(ACK,seq),qos=1)
            if kind==DUMP:
                attempts.append(seq)
                for offset in range(0,len(data),512):
                    body=struct.pack("<III",sequence,offset,len(data))+data[offset:offset+512]
                    c.publish(topic+"/evt",frame(CHUNK,seq,body),qos=1)
                    if len(attempts)==1:
                        break

    dev.on_connect=lambda c,*args:c.subscribe(topic+"/cmd",qos=1)
    dev.on_subscribe=lambda *a:ready.set()
    dev.on_disconnect=lambda *a:disconnected.set()
    dev.on_message=respond
    try:
        with broker(host,port):
            dev.connect(host,port,30)
            dev.loop_start()
            assert ready.wait(8)
            with contextlib.closing(MqttReceiver(host,session,port)) as receiver:
                receiver.client.publish(receiver.cmd,frame(DUMP,1,struct.pack("<I",2)),qos=1)
                item=Parser().feed(receiver.incoming.get(timeout=5))[0]
                assert item[:2]==(CHUNK,1) and item[2][12:]==data[:512]
                assert confirms.empty()
                ready.clear()
        assert disconnected.wait(10)
        with broker(host,port):
            assert ready.wait(15)
            with contextlib.closing(MqttReceiver(host,session,port)) as receiver, tempfile.TemporaryDirectory() as folder:
                copy=receiver.request(DUMP,2)
                assert copy==data
                inbox=Inbox(folder)
                saved,new=inbox.store(copy)
                assert new and saved.read_bytes()==data
                retry=receiver.request(DUMP,2)
                assert inbox.store(retry)==(saved,False)
                assert confirms.empty()
                receiver.request(CONFIRM,sequence)
                assert confirms.get(timeout=5)==sequence and confirms.empty()
        print("PASS | loopback broker restart | 512 bytes interrupted | whole record restored | 1 file | 1 confirmation | simulated sender")
    finally:
        dev.disconnect()
        dev.loop_stop()


if __name__=="__main__":
    main()
