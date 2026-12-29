"""One-minute, prompted, out-of-training demonstration of the live recorder."""

import datetime
import json
import math
import queue
import threading
import time
import tkinter as tk
from tkinter import ttk

import serial
from serial.tools.list_ports import comports

from motion_board import ERROR, ERRORS, ROOT, SCORE, Client, decode

PLAN = [
    (6, "tap"),
    (15, "vibration"),
    (24, "vibration"),
    (33, "tap"),
    (42, "vibration"),
    (51, "tap"),
]
END = 62
OUT = ROOT / "results" / "release_checks"


def evaluate(events):
    checks = []
    used = set()
    for t, label in PLAN:
        # Trigger index is referenced to the first sample, about 0.2 s after mode change.
        # A valid cue response can begin up to 0.35 s early or 3 s after the cue.
        candidates = [i for i, r in enumerate(events) if -0.35 <= r["id"] / 200 - t <= 3.0]
        used.update(candidates)
        guess = (
            events[candidates[0]]["label"]
            if len(candidates) == 1
            else ("miss" if not candidates else "multiple")
        )
        checks.append(dict(cue_s=t, requested=label, prediction=guess, correct=guess == label))
    return checks, [e["id"] for i, e in enumerate(events) if i not in used]


def capture(send, stop):
    devices = [p.device for p in comports() if (p.vid, p.pid) == (0x1A86, 0x55D3)]
    if len(devices) != 1:
        raise RuntimeError("Connect the ESP32-S3 to the UART USB socket.")
    s = serial.Serial(baudrate=115200, timeout=0.03, write_timeout=3)
    s.port = devices[0]
    s.dtr = s.rts = False
    events = []
    with s:
        time.sleep(1.5)
        s.reset_input_buffer()
        c = Client(s)
        before = c.stats()
        c.mode(3, 2)
        started = time.monotonic()
        send(("time", started))
        try:
            while time.monotonic() - started < END and not stop.is_set():
                try:
                    k, _, data = c.read(timeout=0.3)
                except TimeoutError:
                    continue
                if k == ERROR:
                    raise RuntimeError(data.decode("ascii", errors="replace"))
                if k == SCORE:
                    r = decode(data)
                    r["received_s"] = round(time.monotonic() - started, 3)
                    events.append(r)
                    send(("event", r))
        finally:
            c.mode(0)
        time.sleep(0.4)
        after = c.stats()
        delta = {
            k: after[k] - before[k]
            for k in (*ERRORS, "detected", "inferred", "committed", "abandoned_windows")
        }
    checks, extra = evaluate(events)
    summary = dict(
        cues=checks,
        correct=sum(row["correct"] for row in checks),
        extra_events=extra,
        events=events,
        delta=delta,
        rejected=c.parser.rejected,
        cancelled=stop.is_set(),
        time_s=round(time.monotonic() - started, 2),
    )
    OUT.mkdir(parents=True, exist_ok=True)
    name = OUT / datetime.datetime.now().strftime("guided_%Y%m%d_%H%M%S.json")
    name.write_text(json.dumps(summary, indent=2))
    send(("result", summary))


class Demo:
    def __init__(self, win):
        self.win = win
        self.q = queue.Queue()
        self.stop = threading.Event()
        self.active = False
        self.start = None
        win.title("Robot Black Box | Live test")
        win.configure(bg="#0a2132")
        pane = tk.Frame(win, bg="#0a2132")
        pane.pack(padx=30, pady=22, fill="both", expand=True)

        def text(size, color, bold=False, **kw):
            w = tk.Label(
                pane,
                font=("Segoe UI", size, "bold" if bold else "normal"),
                anchor="w",
                justify="left",
                fg=color,
                bg="#0a2132",
                wraplength=590,
                **kw,
            )
            w.pack(fill="x", pady=5)
            return w

        text(11, "#6cf0cd", True, text="ROBOT BLACK BOX     /     ESP32-S3     /     LIVE TEST")
        self.title = text(26, "white", True, text="Ready for a 62-second test?")
        self.tip = text(
            13,
            "#d4e9f0",
            height=3,
            text="Keep the sensor attached to the support. Follow six cues. Leave the setup still between them. Do not touch the electronics.",
        )
        self.bar = ttk.Progressbar(pane, maximum=END, length=590)
        self.bar.pack(fill="x", pady=12)
        self.status = text(
            11,
            "#c2d7e4",
            text="The ESP32 saves each triggered window. This test never trains the model.",
        )
        self.last = text(
            13,
            "#70e7d7",
            True,
            text="Predictions appear about 4 seconds after a trigger.",
            height=2,
        )
        self.button = tk.Button(
            pane,
            text="Start live test",
            command=self.click,
            bg="#63e6c4",
            fg="#0a2132",
            padx=20,
            pady=8,
            font=("Segoe UI", 12, "bold"),
            relief="flat",
        )
        self.button.pack(anchor="w", pady=8)
        win.protocol("WM_DELETE_WINDOW", self.close)
        win.after(45, self.tick)

    def close(self):
        if self.active:
            self.stop.set()
        else:
            self.win.destroy()

    def click(self):
        if self.active:
            self.stop.set()
            return
        self.stop.clear()
        self.active = True
        self.title.config(text="Connecting to ESP32…")
        self.tip.config(text="Leave your hands off the support until the first cue.")
        self.last.config(text="Waiting for a completed sensor window")
        self.button.config(text="Stop")
        threading.Thread(target=self.worker, daemon=False).start()

    def worker(self):
        try:
            capture(self.q.put, self.stop)
        except Exception as exc:
            self.q.put(("error", str(exc)))

    def tick(self):
        while not self.q.empty():
            kind, x = self.q.get()
            if kind == "time":
                self.start = x
            elif kind == "event":
                self.last.config(
                    text=f"Last prediction   /   {x['label'].upper()}     ·     {x['processing_us'] / 1000:.2f} ms processing"
                )
            else:
                self.active = False
                self.start = None
                self.button.config(text="Run again")
                if kind == "error":
                    self.title.config(text="Check the USB connection")
                    self.tip.config(text=x)
                else:
                    self.title.config(text="Stopped" if x["cancelled"] else "Test complete")
                    self.tip.config(
                        text=f"{len(x['events'])} events received. {x['delta']['committed']} written to flash. {x['correct']} of 6 planned cues matched. The recorder is now idle."
                    )
                    self.status.config(
                        text="Results saved separately from training. You can close this window."
                    )
        if self.start is not None:
            t = time.monotonic() - self.start
            self.bar["value"] = min(t, END)
            title, tip = "Rest", "Keep still until the test ends."
            for when, action in PLAN:
                if t < when:
                    title, tip = "Rest", f"Keep still. Next cue in {math.ceil(when - t)} seconds."
                    break
                if t < when + 2:
                    title, tip = (
                        (
                            "Tap once",
                            "One fingertip tap on the cover away from the electronics, then rest.",
                        )
                        if action == "tap"
                        else (
                            "Wiggle now",
                            "Gently wiggle the edge up and down a few millimetres until the cue ends.",
                        )
                    )
                    break
            self.title.config(text=title, fg="#73f3d2" if title != "Rest" else "#ffffff")
            self.tip.config(text=tip)
            self.status.config(
                text=f"{max(0, math.ceil(END - t))} seconds left    /    Live MPU6050 input    /    INT8 on the ESP32"
            )
        self.win.after(45, self.tick)


if __name__ == "__main__":
    window = tk.Tk()
    Demo(window)
    window.mainloop()
