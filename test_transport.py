import tempfile,unittest
from pathlib import Path
from edge_transport import *
def sample_record(sequence=1,value=.5):
    samples=struct.pack("<1024f",*([value]*1024))
    prefix=struct.pack("<9IiI",JMAGIC,1,sequence,77,100,0,1000,0,1024,19,4096)
    return prefix+struct.pack("<5I",zlib.crc32(prefix+samples),COMMIT,0xffffffff,0xffffffff,0xffffffff)+samples
class TransportTests(unittest.TestCase):
    def test_resync(self):
        f=frame(STATS,42,struct.pack("<I",12345));p=Parser();output=[]
        bad=bytearray(f);bad[-1]^=1
        for byte in b"boot log"+bytes(bad)+f+f:
            output.extend(p.feed(bytes([byte])))
        self.assertEqual(output,[(STATS,42,struct.pack("<I",12345))]*2)
        self.assertEqual(p.rejected,1)
    def test_header_corruption(self):
        f=bytearray(frame(STATS,1));f[8]^=1
        p=Parser();self.assertEqual(p.feed(f),[]);self.assertEqual(p.rejected,1)
    def test_cpp_parity(self):
        p=Path("results/wire_fixture.hex")
        self.assertTrue(p.exists())
        self.assertEqual(p.read_text().strip(),frame(STATS,42,struct.pack("<I",12345)).hex())
    def test_durable_dedup(self):
        with tempfile.TemporaryDirectory() as folder:
            inbox=Inbox(folder)
            data=sample_record()
            path,new=inbox.store(data);self.assertTrue(new)
            inbox=Inbox(folder);self.assertEqual(inbox.store(data),(path,False))
            with self.assertRaises(ValueError):inbox.store(sample_record(value=1.0))
            bad=bytearray(sample_record(2));bad[-1]^=1
            with self.assertRaises(ValueError):inbox.store(bad)
            self.assertEqual(len(list(Path(folder).rglob("*.rbx"))),1)
    def test_interrupted_commit(self):
        f=bytearray(sample_record());f[48:52]=b"\xff"*4
        with self.assertRaises(ValueError):parse_record(f)
if __name__=="__main__":unittest.main(verbosity=2)
