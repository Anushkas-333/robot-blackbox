import contextlib
import json
from pathlib import Path
import struct
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import patch
import zlib

import board_replay_check as audit
import edge_transport as wire


def pack_record(seq, trigger, score, wave):
    prefix = struct.pack("<9IiI", wire.JMAGIC, 1, seq, trigger, 4000, 0, 1000, 0, 1024, score, 4096)
    return prefix + struct.pack("<5I", zlib.crc32(prefix + wave), wire.COMMIT, *([0xffffffff]*3)) + wave


class MockBoard:
    def __init__(self):
        self.queue = []
        self.in_waiting = 0
        self.resets = 0
        self.confirmed = []

    @property
    def rts(self):
        return False

    @rts.setter
    def rts(self, value):
        if value:
            self.resets += 1

    def read(self, n):
        return b""

    def stats(self):
        return dict.fromkeys(wire.STATS_FIELDS, 0) | {"received": 1}

    def request(self, kind, payload, **options):
        if kind == wire.CONFIRM:
            seq, = struct.unpack("<I", payload)
            assert self.queue and wire.parse_record(self.queue[0])[0]["sequence"] == seq
            self.confirmed.append(seq)
            self.queue.pop(0)
        elif kind == wire.DUMP:
            if self.queue:
                return [(wire.INVENTORY, 0, self.queue[0])]
        else:
            raise AssertionError(kind)
        return [(wire.ACK, 0, b"")]


class ReplayTests(unittest.TestCase):
    def exercise(self, corrupt=False, reverse=False, manual=False):
        with tempfile.TemporaryDirectory() as temp, contextlib.chdir(temp):
            raw = bytearray(16000)
            for i in (500, 2200):
                struct.pack_into("<f", raw, 4*i, 1.0)
            path = Path("signal.f32")
            path.write_bytes(raw)
            expected = [500, 2200]
            self.assertEqual(list(audit.expected_triggers(raw)), expected)
            out = Path("audit")
            out.mkdir()
            board = MockBoard()

            def emit(client, *args):
                for seq in ([1, 2] if reverse else [2, 1]):
                    i = expected[seq-1]
                    wave = raw[4*(i-256):4*(i+768)]
                    if corrupt:
                        wave[-1] ^= 1  # Valid CRC but wrong waveform.
                    client.queue.append(pack_record(seq, i, seq, wave))
                stats = client.stats() | dict(committed=2, detected=2, inferred=2)
                summary = dict(stats=stats, blocks_sent=63, blocks_acknowledged=63, transport_errors=[])
                (out / "stream_test.json").write_text(json.dumps(summary))
                (out / "test_timing.csv").write_text("trigger_sample\n500\n2200\n")

            args = SimpleNamespace(path=path, seconds=4, reset=not manual, manual_reset=manual, cnn=False, load=0, device="mock")
            with patch("builtins.input", return_value="") as prompt, patch.object(audit, "Client", lambda p: p), patch.object(audit.time, "sleep"), \
                 patch.object(audit.bench, "OUT", out), patch.object(audit.bench, "stream", emit):
                if corrupt:
                    with self.assertRaisesRegex(RuntimeError, "waveform"):
                        audit.run(args, board, out)
                    self.assertEqual(board.confirmed, [])
                elif reverse:
                    with self.assertRaisesRegex(RuntimeError, "Bench checks failed"):
                        audit.run(args, board, out)
                    self.assertFalse(json.loads((out / "audit.json").read_text())["checks"]["priority_order"])
                else:
                    audit.run(args, board, out)
                    self.assertEqual(board.confirmed, [2, 1])
                    self.assertEqual(board.resets, int(not manual))
                    self.assertEqual(prompt.call_count, int(manual))
                    self.assertTrue(all(json.loads((out / "audit.json").read_text())["checks"].values()))

    def test_manual_reset_prompt(self):
        self.exercise(manual=True)

    def test_reset_and_ack(self):
        self.exercise()

    def test_bad_data_never_acked(self):
        self.exercise(corrupt=True)

    def test_order_detected(self):
        self.exercise(reverse=True)
