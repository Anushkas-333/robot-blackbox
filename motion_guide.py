"""Guided collection for the Robot Black Box. No flashing or automatic labels."""

import math
import queue
import threading
import tkinter as tk
from tkinter import ttk

import motion_capture as mc

INK, TEAL, AMBER, GRAY = "#152943", "#00695c", "#9b4100", "#496078"
PAPER = "#f5f8fc"


class Guide:
    def __init__(self, root):
        self.root = root
        root.title("Robot Black Box  |  Motion recordings")
        root.configure(bg=PAPER)
        root.resizable(True, True)
        self.msg = queue.Queue()
        self.stop = threading.Event()
        self.busy = self.closing = False
        self.pending = None
        frame = tk.Frame(root, bg=PAPER)
        frame.pack(fill="both", expand=True, padx=28, pady=20)

        def line(size, color, weight="normal", **kw):
            x = tk.Label(
                frame,
                bg=PAPER,
                fg=color,
                font=("Segoe UI", size, weight),
                anchor="w",
                justify="left",
                wraplength=560,
                **kw,
            )
            x.pack(fill="x", pady=4)
            return x

        line(10, TEAL, "bold", text="ROBOT BLACK BOX     /     LIVE ACCELEROMETER")
        self.title = line(20, INK, "bold")
        self.count = line(11, GRAY)
        self.bar = ttk.Progressbar(frame, length=550, maximum=30, mode="determinate")
        self.bar.pack(fill="x", pady=9)
        self.action = line(25, TEAL, "bold")
        self.tip = line(12, INK, height=3)
        self.note = line(10, GRAY, height=3)
        buttons = tk.Frame(frame, bg=PAPER)
        buttons.pack(fill="x", pady=9)
        self.go = tk.Button(
            buttons,
            text="Start",
            bg=TEAL,
            fg="white",
            activebackground="#08544d",
            activeforeground="white",
            relief="flat",
            padx=22,
            pady=9,
            font=("Segoe UI", 11, "bold"),
            command=self.primary,
        )
        self.go.pack(side="left")
        self.alt = tk.Button(
            buttons,
            text="Close",
            bg="#dee7f2",
            fg=INK,
            relief="flat",
            padx=18,
            pady=9,
            font=("Segoe UI", 11),
            command=self.secondary,
        )
        self.alt.pack(side="right")
        self.ready()
        root.protocol("WM_DELETE_WINDOW", self.close)
        root.after(50, self.poll)

    def ready(self, message=""):
        totals = mc.counts()
        self.label, self.number = mc.activity(totals)
        self.count.config(text="       ".join(f"{k.title()}   {totals[k]} / 5" for k in mc.LABELS))
        self.alt.config(text="Close", state="normal")
        self.bar["value"] = 0
        self.note.config(
            text=message
            or "Keep the ESP32 on the desk with slack in the wires. Only move the support. Never tap the electronics."
        )
        if not self.label:
            self.title.config(text="15 sessions saved")
            self.action.config(text="Collection complete", fg=TEAL)
            self.tip.config(
                text="The recordings are in data/motion. Review the labels before training."
            )
            self.go.config(text="Done", state="disabled")
            return
        self.title.config(text=f"{self.label.title()}   /   Session {self.number} of 5")
        self.action.config(text="Ready for 30 seconds?", fg=INK)
        tips = {
            "normal": (
                "Secure the sensor flat on a closed notebook or small box. Press Start and leave it completely still."
                if self.number <= 2
                else "On each green cue, slowly slide the support a little, then rest. Alternate directions."
            ),
            "tap": "On each green cue, tap the cover once with a fingertip. Keep away from the electronics. Rest between taps.",
            "vibration": "On each green cue, wiggle the edge of the cover gently and quickly for two seconds. No impacts. Rest between cues.",
        }
        self.tip.config(text=tips[self.label])
        self.go.config(text="Start recording", state="normal")

    def primary(self):
        if self.busy or not self.label:
            return
        if self.pending:
            try:
                saved = mc.accept(self.pending)
            except Exception as exc:
                self.note.config(text=str(exc))
                return
            self.pending = None
            self.ready(
                f"Saved {saved.parent.name}/{saved.name}. Check that the wires are slack before the next session."
            )
            return
        self.busy = True
        self.stop.clear()
        self.go.config(state="disabled", text="Recording")
        self.alt.config(text="Cancel")
        self.action.config(text="Getting ready…", fg=GRAY)
        self.tip.config(text="Rest the support on the desk. Watch this window for cues.")
        self.note.config(text="Connecting to your ESP32-S3.")
        threading.Thread(target=self.worker, daemon=False).start()

    def worker(self):
        try:
            result = mc.record(self.label, lambda s, n: self.msg.put(("tick", (s, n))), self.stop)
            self.msg.put(("done", result))
        except Exception as exc:
            self.msg.put(("error", str(exc)))

    def poll(self):
        # The serial reader runs separately, so drawing the cues cannot block it.
        latest = None
        while not self.msg.empty():
            latest = self.msg.get_nowait()
        if latest:
            kind, val = latest
            if kind == "tick":
                s, n = val
                self.bar["value"] = min(s, 30)
                title, tip, act = mc.cue(self.label, self.number, s)
                self.action.config(text=title, fg=TEAL if act else GRAY)
                self.tip.config(text=tip)
                self.note.config(
                    text=f"{max(0, math.ceil(30 - s))} s remaining     /     {n:,} samples"
                )
            else:
                self.busy = False
                if self.closing:
                    self.root.destroy()
                    return
                if self.stop.is_set():
                    self.ready("Cancelled. No session was added to training.")
                elif kind == "error":
                    self.ready(val)
                else:
                    base, info = val
                    if info["problems"]:
                        self.ready("Please repeat. " + " ".join(info["problems"]))
                    else:
                        self.pending = base
                        self.bar["value"] = 30
                        self.action.config(text="Did you follow the cues?", fg=INK)
                        self.tip.config(
                            text=f"{info['samples']:,} samples at {info['steady_host_samples_s']:.1f} Hz. "
                            f"{len(info['triggers'])} complete triggers. No gaps or overflows."
                        )
                        self.note.config(
                            text="Save only if you performed the requested activity. If you missed cues or the sensor slipped, repeat the trial."
                        )
                        self.go.config(text="Save session", state="normal")
                        self.alt.config(text="Redo")
        self.root.after(45, self.poll)

    def secondary(self):
        if self.busy:
            self.stop.set()
            self.alt.config(state="disabled")
        elif self.pending:
            self.pending = None
            self.ready("Previous take kept outside the training data.")
        else:
            self.close()

    def close(self):
        if self.busy:
            self.closing = True
            self.stop.set()
        else:
            self.root.destroy()


if __name__ == "__main__":
    window = tk.Tk()
    Guide(window)
    window.mainloop()
