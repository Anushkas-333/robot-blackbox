"""Exercise the complete Python fixture client over a simulated device's framed replies.
The simulated device uses frozen host outputs, never claim these are MCU results.
"""
from pathlib import Path
import struct,tempfile,unittest,json
import blackbox_client as bench
from edge_transport import *
class FakePort:
    def __init__(self):
        self.parser=Parser();self.buffer=bytearray();self.saved=[];self.cnn=False
        self.raw=(bench.FIX/"raw_clips.f32").read_bytes()
        self.features=(bench.FIX/"reference_inputs.i8").read_bytes()
        self.cnn_inputs=Path("results/cnn/reference_cnn_inputs.i8").read_bytes()
        self.cnn_scores=Path("results/cnn/reference_cnn_scores.i8").read_bytes()
        self.ref={int(r[1]):int(r[2]) for r in (line.split() for line in (bench.FIX/"replay.txt").read_text().splitlines())}
    @property
    def in_waiting(self):return len(self.buffer)
    def read(self,n):
        out=bytes(self.buffer[:n]);del self.buffer[:n];return out
    def flush(self):pass
    def write(self,data):
        for kind,seq,body in self.parser.feed(data):
            if kind==MODE:
                self.cnn=struct.unpack("<II",body)[1]==1
                self.saved=[]
            elif kind==CLIP:
                id_=struct.unpack_from("<I",body)[0];clip=body[4:]
                assert clip==self.raw[id_*4096:(id_+1)*4096]
                if self.cnn:
                    inputs=self.cnn_inputs[id_*256:(id_+1)*256];score_bytes=self.cnn_scores[id_*3:(id_+1)*3];score=struct.unpack("<3b",score_bytes)[0]
                else:
                    inputs=self.features[id_*5:(id_+1)*5];score=self.ref[id_];score_bytes=struct.pack("<3b",score,0,0)
                self.buffer.extend(frame(SCORE,seq,struct.pack("<IIII",id_,100,1000,len(inputs))+inputs+score_bytes))
                self.saved.append((id_,score,clip))
            elif kind==FLUSH:
                for id_,score,clip in sorted(self.saved,key=lambda r:-r[1])[:4]:
                    self.buffer.extend(frame(SAVED,seq,struct.pack("<ii",id_,score)+clip))
                self.saved=[]
            elif kind==STATS:
                self.buffer.extend(frame(STATUS,seq,b"\x00"*(4*len(STATS_FIELDS))));continue
            else:raise AssertionError(f"Unexpected command {kind}")
            self.buffer.extend(frame(ACK,seq))
        return len(data)
class TestFixture(unittest.TestCase):
    def test_fixture_client_both_models(self):
        old=bench.OUT
        try:
            with tempfile.TemporaryDirectory() as temp:
                bench.OUT=Path(temp)
                c=Client(FakePort())
                bench.fixture(c)
                bench.fixture(c,True)
                for name in ("features","cnn"):
                    d=json.loads((bench.OUT/f"{name}_fixture.json").read_text())
                    self.assertEqual(d["input_mismatches"],0)
                    self.assertEqual(d["score_mismatches_vs_laptop"],0)
                    self.assertEqual(d["payloads_verified"],24)
                    self.assertTrue(d["matches_expected_ids"])
                self.assertEqual(json.loads((bench.OUT/"features_fixture.json").read_text())["retained_collisions"],21)
        finally:bench.OUT=old
if __name__=="__main__":unittest.main(verbosity=2)
