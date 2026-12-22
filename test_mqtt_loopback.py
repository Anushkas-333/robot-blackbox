"""Exercise the real MQTT broker and Python byte-budget receiver against an emulated device."""
import asyncio
import socket
import subprocess
import sys
import tempfile
import threading
import time
import struct
from pathlib import Path
from edge_transport import *
from mqtt_upload import MqttReceiver,CHUNK
from test_transport import sample_record
import paho.mqtt.client as mqtt
def main():
    with socket.socket() as sock:sock.bind(("127.0.0.1",0));port=sock.getsockname()[1]
    with tempfile.TemporaryDirectory() as tmp:
        with Path("results/mqtt_loopback_broker.log").open("w+") as log:
            proc=subprocess.Popen([sys.executable,"local_broker.py","--port",str(port)],stdout=log,stderr=log)
            try:
                for _ in range(60):
                    if proc.poll() is not None:log.seek(0);raise RuntimeError(log.read())
                    try:
                        with socket.create_connection(("127.0.0.1",port),timeout=.2):break
                    except OSError:time.sleep(.1)
                else:raise RuntimeError("Broker did not start")
                ready=threading.Event();confirmed=[]
                session="integration-test";topic=f"blackbox/{session}"
                device=mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
                device.on_connect=lambda c,u,f,r,p:c.subscribe(topic+"/cmd",qos=1)
                device.on_subscribe=lambda *a:ready.set()
                data=sample_record(7)
                def message(c,u,msg):
                    for kind,request,body in Parser().feed(msg.payload):
                        if kind==DUMP:
                            chunks=[struct.pack("<III",7,i,len(data))+data[i:i+512] for i in range(0,len(data),512)]
                            for chunk in list(reversed(chunks))+[chunks[0]]:
                                c.publish(topic+"/evt",frame(CHUNK,request,chunk),qos=1)
                        elif kind==CONFIRM:
                            confirmed.append(struct.unpack("<I",body)[0])
                            c.publish(topic+"/evt",frame(ACK,request),qos=1)
                device.on_message=message
                device.connect("127.0.0.1",port);device.loop_start()
                if not ready.wait(5):raise RuntimeError("Emulated device unavailable")
                c=MqttReceiver("127.0.0.1",session,port)
                try:
                    record=c.request(DUMP,2);assert record==data
                    path,new=Inbox(tmp).store(record);assert new and path.exists()
                    c.request(CONFIRM,7);assert confirmed==[7]
                    reread=c.request(DUMP,2);assert Inbox(tmp).store(reread)==(path,False)
                    c.request(CONFIRM,7);assert confirmed==[7,7]
                finally:c.close();device.disconnect();device.loop_stop()
                print("Real loopback MQTT broker, reordered/duplicate chunk reception, durable inbox and application ACK: PASS")
            finally:
                proc.terminate();proc.wait(timeout=10)
if __name__=="__main__":main()

