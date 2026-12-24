import unittest,struct,copy,json
from pathlib import Path
import device_io as io,tag_ops as tm
class TestDevices(unittest.TestCase):
    def setUp(self):
        self.p=json.loads(Path(__file__).with_name('device_lab.json').read_text(encoding='utf-8-sig'))
    def test_map(self):
        a=io.compile_map(self.p)
        self.assertEqual(len(a['Tags']),9)
        tm.plan(a,dict(channels=[],connections=[],tags=[]))
        for i,k,v in [(0,'unit',0),(-1,'baud',1200),(3,'slot',32),(2,'endpoint','opc.tcp://192.0.2.1:4840')]:
            x=copy.deepcopy(self.p)
            x['sources'][i][k]=v
            with self.assertRaises(ValueError):io.compile_map(x)
    def test_codecs(self):
        self.assertEqual(io.crc(bytes.fromhex('01030000000a')).hex(),'c5cd')
        for order in ['ABCD','CDAB','BADC','DCBA']:
            class TCP:
                def sendall(self,b):
                    self.data=b[:4]+bytes.fromhex('0007010304')+bytes(struct.pack('>f',37.5)['ABCD'.index(i)] for i in order)
                def recv(self,n):
                    v=self.data[:1];self.data=self.data[1:];return v
            value,b=io.sample(dict(kind='tcp',unit=1),dict(type='float',area='holding',number=2,order=order,scale=2,bias=-5),TCP(),20)
            self.assertEqual(value,70)
            self.assertEqual(b,bytes.fromhex('0000428c'))
    def test_native(self):
        for t,n,out in [('bit','X0.1','0.1'),('word','W2','W2'),('byte','B3','R3'),('float','D4','D4')]:
            self.assertEqual(tm.address(dict(Area='DB',Number='DB7.DB'+n,Type=t),tm.S7),'DB7,D'+out)
        with self.assertRaises(ValueError):tm.address(dict(Area='DB',Number='DB7.DBX0.8',Type='bit'),tm.S7)
        with self.assertRaises(ValueError):tm.address(dict(Area='item',Number='Tag|invalid'),tm.DA)
    def test_stale(self):
        g=object.__new__(io.Gateway)
        g.states={'g':(0,{},None,0)}
        g.layout={(3,0):('g','name',0)}
        self.assertEqual(g.payload(3,0,1),b'\x83\x02')
if __name__=='__main__':unittest.main()
