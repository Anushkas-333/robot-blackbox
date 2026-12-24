"""Run a private-hotspot MQTT test. Credentials are entered locally and never logged."""
import argparse
import contextlib
import ipaddress
import re
import json
from pathlib import Path
import secrets
import socket
import struct
import subprocess
import sys
import time
import tkinter as tk
from tkinter import simpledialog

import serial
import blackbox_client as bench
from board_replay_check import check, expected_triggers, peek
from edge_transport import DUMP, CONFIRM, Client, Parser, Inbox, frame, parse_record
from mqtt_upload import MqttReceiver, CHUNK


def login(ip, tcp_port, session):
    root = tk.Tk()
    root.withdraw()
    def cancel_idle_dialog():
        for dialog in root.winfo_children():
            if isinstance(dialog,simpledialog.Dialog):
                dialog.cancel()
    root.after(180000, cancel_idle_dialog)
    root.attributes("-topmost", True)
    try:
        current = None
        if sys.platform == "win32":
            text = subprocess.run(["netsh","wlan","show","interfaces"],capture_output=True,
                creationflags=subprocess.CREATE_NO_WINDOW).stdout.decode("utf-8",errors="replace")
            match = re.search(r"(?m)^\s*SSID\s*:\s*(.+?)\s*$",text)
            if match and "\ufffd" not in match.group(1):
                current = match.group(1)
        ssid = simpledialog.askstring("Robot Black Box | Private 2.4 GHz hotspot",
            "Connect this laptop to your private hotspot first.\n"
            "A temporary local MQTT broker will use " + ip + ".\n"
            "Check this is your private hotspot name with 2.4 GHz enabled.\n"
            "Press OK to continue or Cancel to stop.", initialvalue=current or "", parent=root)
        if not ssid: raise SystemExit("No hotspot name entered. Wireless test skipped.")
        if current and current != ssid:
            raise SystemExit("The network names differ. Connect the laptop to the same hotspot and retry.")
        password = simpledialog.askstring("Robot Black Box | ESP32 Wi-Fi",
            "Enter your private hotspot password.\nIt will be sent by USB to the board and kept in RAM.",
            show="*", parent=root)
        check(password and 8 <= len(password.encode()) <= 63, "Canceled or invalid password length")
        def field(value, size):
            b = value.encode()
            check(len(b) < size and b"\0" not in b, "Invalid setting length")
            return b.ljust(size, b"\0")
        return field(ssid, 33)+field(password, 65)+field(f"mqtt://{ip}:{tcp_port}",128)+field(session,64)
    finally:
        root.destroy()


@contextlib.contextmanager
def broker(host, port):
    proc = subprocess.Popen([sys.executable, "local_broker.py", "--bind", host, "--port", str(port)],
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
    try:
        for _ in range(100):
            check(proc.poll() is None, "Broker could not start")
            try:
                with socket.create_connection((host, port), timeout=.2):
                    break
            except OSError:
                time.sleep(.1)
        else:
            raise RuntimeError("Could not reach the local broker")
        yield
    finally:
        if proc.poll() is None:
            proc.terminate()
        proc.wait(timeout=10)


def link_status(client):
    fields=("associated","ip_acquired","mqtt_connected","disconnects","last_reason","broker_errors")
    reply=client.request(10,terminal=(0x87,),timeout=3)[-1][2]
    return dict(zip(fields,struct.unpack("<6I", reply)))


def online(client, state, timeout=45):
    end = time.monotonic()+timeout
    while time.monotonic()<end:
        stats = client.stats()
        if bool(stats["wifi_connected"]) == state:
            return stats
        if state and stats["received"] < 3:
            raise RuntimeError("Device rebooted during networking startup")
        time.sleep(.5)
    print("No transition. Free internal heap:",stats["free_internal_heap"],"bytes. Packets:",stats["received"])
    info=link_status(client)
    if state and not info["associated"]:
        cause={201:"hotspot not found on 2.4 GHz",202:"authentication failed",203:"association failed",
            204:"handshake timed out",210:"no compatible hotspot security",
            211:"authentication mode mismatch",212:"signal below threshold"}
        raise TimeoutError("Wi-Fi association failed. "+cause.get(info["last_reason"],str(info["last_reason"])))
    if state and not info["ip_acquired"]:
        raise TimeoutError("Joined hotspot but did not obtain an IP address")
    raise TimeoutError("MQTT connection state did not change. Check client isolation and the local firewall.")


def run(args):
    ip = args.host
    check(any(ipaddress.ip_address(ip) in ipaddress.ip_network(net) for net in
              ("10.0.0.0/8","192.168.0.0/16","172.16.0.0/12")), "Use the private hotspot IPv4 address")
    session = secrets.token_hex(16)
    config = login(ip, args.tcp_port, session)
    out = Path("results/board")/time.strftime("wifi_%Y%m%d_%H%M%S")
    out.mkdir()
    report = {}
    def save(stage):
        report["stage"] = stage
        (out/"wifi.json").write_text(json.dumps(report,indent=2))
        print(stage, flush=True)
    port = serial.Serial(baudrate=115200,timeout=.05,write_timeout=3)
    port.port = args.port
    port.dtr = port.rts = False
    source = Path("results/board/collision-03-15-12-53.f32")
    raw = source.read_bytes()[:48000]
    expected = list(expected_triggers(raw))
    inbox = Inbox("results/board/inbox","esp32s3")
    with port:
        time.sleep(1.5)
        port.reset_input_buffer()
        c = Client(port)
        check(peek(c) is None, "Download pending records first")
        report["before"] = c.stats()
        save("USB ready")
        try:
            with broker(ip, args.tcp_port):
                report["starting_link"]=link_status(c)
                c.request(9,config,timeout=20)
                del config
                save("Waiting for the ESP32 to join the broker")
                report["connected"] = online(c,True)
                report["connected_link"]=link_status(c)
                time.sleep(1)
                save("Connected. Streaming 12 seconds")
                bench.OUT = out
                bench.stream(c,source,12,0,True)
                first = peek(c)
                check(first is not None, "Empty journal")
                with contextlib.closing(MqttReceiver(ip,session,args.tcp_port)) as rx:
                    seq = rx.sequence
                    rx.client.publish(rx.cmd,frame(DUMP,seq,struct.pack("<I",2)),qos=1)
                    packets = Parser().feed(rx.incoming.get(timeout=14))
                    check(len(packets)==1 and packets[0][:2]==(CHUNK,seq), "Expected first chunk")
                    record_id, offset, size = struct.unpack_from("<III",packets[0][2])
                    check(offset==0 and record_id==parse_record(first)[0]["sequence"],"Unexpected sequence")
                    report["first_chunk_payload_bytes"]=len(packets[0][2])-12
                    save("First chunk received. Interrupting broker before confirmation")
            report["disconnected"] = online(c,False,20)
            time.sleep(5)
            check(peek(c)==first, "Unconfirmed record changed after interruption")
            save("Outstanding record preserved. Restarting broker")
            with broker(ip,args.tcp_port):
                report["reconnected"]=online(c,True,60)
                time.sleep(2)
                with contextlib.closing(MqttReceiver(ip,session,args.tcp_port)) as rx:
                    records=[]
                    start = time.monotonic()
                    for i in range(len(expected)):
                        data = rx.request(DUMP,2,timeout=25)
                        check(data is not None,"Missing record")
                        meta,wave = parse_record(data)
                        k=meta["id"]
                        check(k in expected and wave==raw[4*(k-256):4*(k+768)],"Waveform mismatch")
                        if i==0:
                            check(data==first, "Interrupted transfer returned different bytes")
                        path,new=inbox.store(data)
                        check(path.read_bytes()==data,"Unverified local file")
                        rx.request(CONFIRM,meta["sequence"])
                        records.append(meta)
                    report["download_seconds"]=time.monotonic()-start
                    report["records"]=records
                    check(sorted(r["id"] for r in records)==expected, "Duplicate or missing event")
                    check(records==sorted(records,key=lambda r:(-r["score"],r["sequence"])), "Unexpected order")
                    check(rx.request(DUMP,2) is None and peek(c) is None,"Queue not empty")
                    report["final"]=c.stats()
                    save("PASS")
        finally:
            # Clear temporary wireless credentials in RAM, even after a failed connection.
            if "starting_link" in report:
                with contextlib.suppress(Exception):
                    report["last_link"]=link_status(c)
                    print("Connection diagnostics",report["last_link"],flush=True)
            port.rts=True
            time.sleep(.15)
            port.rts=False
            time.sleep(2)
            port.reset_input_buffer()
            report["after_reset"]=Client(port).stats()
            save(report["stage"])


if __name__ == "__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--port",required=True)
    p.add_argument("--host",required=True)
    p.add_argument("--tcp-port",type=int,default=1883)
    try:
        run(p.parse_args())
    except (RuntimeError, TimeoutError, OSError) as error:
        raise SystemExit(str(error))
