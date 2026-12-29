"""Hardware-free tests of the guided capture flow. Test data stay in a temporary directory."""

import struct
import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import motion_capture as mc


class RecordingTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.enterContext(patch.object(mc, "DATA", Path(tmp.name) / "data" / "motion"))
        self.enterContext(patch.object(mc, "LOG", Path(tmp.name) / "audit"))
        port = SimpleNamespace(device="mock", vid=0x1A86, pid=0x55D3)
        self.enterContext(patch.object(mc, "comports", return_value=[port]))
        self.enterContext(patch.object(mc.serial, "Serial", MagicMock()))
        self.clock = 0.0
        self.enterContext(
            patch.object(
                mc, "time", SimpleNamespace(sleep=lambda x: None, monotonic=lambda: self.clock)
            )
        )
        self.client = MagicMock()
        self.client.stats.return_value = dict.fromkeys(mc.COUNTERS, 0)
        self.client.parser.rejected = 0
        self.client.read.side_effect = self.packet
        self.enterContext(patch.object(mc, "Client", return_value=self.client))
        self.i = 0
        self.label = "normal"

    def packet(self, timeout):
        self.clock += 0.05
        payload = struct.pack("<I", self.i)
        for k in range(self.i, self.i + 10):
            z = 4096 + k % 2
            if self.label != "normal" and k // 200 in mc.CUES:
                if k % 200 == 0 or (self.label == "vibration" and k % 17 == 0):
                    z += 1700
            payload += struct.pack("<hhh", 0, 0, z)
        self.i += 10
        return mc.RAW_MOTION, 0, payload

    def run_capture(self):
        return mc.record(self.label, lambda seconds, n: None, threading.Event())

    def test_sessions(self):
        for self.label in mc.LABELS:
            self.i = 0
            base, info = self.run_capture()
            self.assertFalse(info["problems"])
            self.assertEqual(info["windows"], 5 if self.label == "normal" else 4)
            self.assertEqual(mc.counts()[self.label], 0)
            mc.accept(base)
            self.assertEqual(mc.counts()[self.label], 1)
            with self.assertRaises(ValueError):
                mc.accept(base)
        self.assertEqual([args.args[0] for args in self.client.mode.call_args_list], [2, 0] * 3)

    def test_reject_missing_start(self):
        self.i = 1
        base, info = self.run_capture()
        self.assertTrue(info["problems"])
        with self.assertRaises(ValueError):
            mc.accept(base)

    def test_reject_overflow(self):
        zero = dict.fromkeys(mc.COUNTERS, 0)
        self.client.stats.side_effect = [zero, dict(zero, sensor_overflows=1)]
        self.assertTrue(self.run_capture()[1]["problems"])

    def test_reject_motion_without_events(self):
        self.assertTrue(
            mc.inspect(
                [(0, 0, 0, 1, 1.0)], "tap", dict(counters={}, rejected=0, steady_host_samples_s=200)
            )["problems"]
        )

    def test_return_to_idle_on_error(self):
        self.client.read.side_effect = OSError("mock error")
        with self.assertRaises(OSError):
            self.run_capture()
        self.client.mode.assert_called_with(0)

    def test_schedule(self):
        counts = dict.fromkeys(mc.LABELS, 0)
        for i in range(15):
            k, j = mc.activity(counts)
            self.assertEqual(j, counts[k] + 1)
            counts[k] += 1
        self.assertEqual(counts, dict.fromkeys(mc.LABELS, 5))
        self.assertEqual(mc.activity(counts), (None, 0))
        self.assertTrue(mc.cue("tap", 1, 3)[2])
        self.assertFalse(mc.cue("tap", 1, 6)[2])
        self.assertEqual(mc.cue_matches([4342], 200), 0)
        self.assertEqual(mc.cue_matches([748, 2168, 3586, 4918], 200), 4)
