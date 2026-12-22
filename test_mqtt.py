import unittest,struct
from mqtt_upload import ChunkAssembler
from test_transport import sample_record
class ChunkTests(unittest.TestCase):
    def test_out_of_order_duplicates(self):
        data=sample_record(3)
        chunks=[struct.pack("<III",3,i,len(data))+data[i:i+512] for i in range(0,len(data),512)]
        collector=ChunkAssembler();self.assertIsNone(collector.add(chunks[-1]));self.assertIsNone(collector.add(chunks[-1]))
        for chunk in reversed(chunks[:-1]):
            result=collector.add(chunk)
        self.assertEqual(result,data)
    def test_corruption(self):
        data=sample_record(1)
        c=ChunkAssembler()
        chunk=struct.pack("<III",1,0,len(data))+data[:512]
        c.add(chunk);bad=bytearray(chunk);bad[-1]^=1
        with self.assertRaises(ValueError):c.add(bad)
    def test_missing(self):
        data=sample_record(1);c=ChunkAssembler()
        for i in range(512,len(data),512):
            self.assertIsNone(c.add(struct.pack("<III",1,i,len(data))+data[i:i+512]))
if __name__=="__main__":unittest.main(verbosity=2)
