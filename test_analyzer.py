import unittest, struct, gzip
from analyzer import analyze, classify, is_basic, is_xex
from build_catalog import inventory

def le(n,k=2):return n.to_bytes(k,'little')
def atr(sectors, size=128):
    payload=b''.join(sectors); h=bytearray(16); h[:2]=b'\x96\x02';h[2:4]=le(len(payload)//16&65535);h[4:6]=le(size);h[6:8]=le(len(payload)//16>>16);return bytes(h)+payload
def dos2_image(corrupt=False,sub=False):
    s=[bytearray(128) for i in range(720)]
    s[359][0]=2;s[359][1:3]=le(708 if sub else 707);s[359][3:5]=le(690)
    text=b'10 PRINT "HELLO"\x9b20 GOTO 10\x9b'
    if sub:
        s[360][:16]=b'\x10'+le(8)+le(20)+b'SOURCE     '; directory=s[19]
    else:directory=s[360]
    directory[:16]=b'\x42'+le(1)+le(4)+b'HELLO   LST'
    s[3][:len(text)]=text;s[3][-1]=len(text)
    if corrupt:s[3][-2]=4
    return atr(s)
def sparta_image():
    s=[bytearray(128) for i in range(720)]
    boot=s[0];boot[9:11]=le(5);boot[11:13]=le(720);boot[13:15]=le(710);boot[15]=1;boot[16:18]=le(4);boot[22:30]=b'TESTDISK';boot[31]=128;boot[32]=32
    s[4][4:6]=le(6)
    s[5][3:6]=le(46,3);s[5][6:14]=b'MAIN    '
    text=b'PROC TEST()\x9bBYTE A\x9bRETURN\x9b'
    s[5][23:46]=b'\x08'+le(7)+le(len(text),3)+b'TEST    ACT'+bytes(6)
    s[6][4:6]=le(8);s[7][:len(text)]=text
    return atr(s)

class Tests(unittest.TestCase):
    def test_dos2(self):
        a=analyze(dos2_image(),'ATR')
        self.assertEqual(a['status'],'indexed')
        self.assertEqual(a['files'][0]['path'],'HELLO.LST')
        self.assertEqual(a['files'][0]['type'],'BASIC (listing)')
    def test_corruption(self):
        a=analyze(dos2_image(True),'ATR')
        self.assertEqual(a['status'],'partial');self.assertIn('warning',a['files'][0])
    def test_mydos(self):
        a=analyze(dos2_image(sub=True),'ATR')
        self.assertEqual(a['filesystem'],'MyDOS-compatible')
        self.assertEqual(a['files'][0]['path'],'SOURCE/HELLO.LST')
    def test_sparta(self):
        a=analyze(sparta_image(),'ATR')
        self.assertEqual(a['status'],'indexed')
        self.assertEqual(a['files'][0]['type'],'ACTION! source')
        self.assertEqual(a['volume'],'TESTDISK')
    def test_gzip(self):self.assertEqual(analyze(gzip.compress(dos2_image()),'ATR.GZ')['status'],'indexed')
    def test_basic(self):
        data=struct.pack('<7H',0,256,256,257,257,257,259)+b'\x00\x00\x00'
        self.assertTrue(is_basic(data));self.assertFalse(is_basic(data[:-1]))
    def test_xex(self):
        data=b'\xff\xff'+le(0x2000)+le(0x2001)+b'\x60\x60'
        self.assertTrue(is_xex(data));self.assertFalse(is_xex(data[:-1]))
    def test_classify(self):
        self.assertEqual(classify('FILE.ACT',None)[0],'ACTION! (unverified)')
        self.assertEqual(classify('FILE.XYZ',b'\0\1\2')[0],'Unknown')
    def test_invalid(self):self.assertEqual(analyze(b'not an atr','ATR')['status'],'error')
    def test_inventory(self):
        html='<a href="https://langesite.com/Holmes/A disk #1.atr">disk</a><a href="https://langesite.com/Holmes/A disk #1.atr">dup</a><a href="https://langesite.com/Holmes/F.dcm.gz">gz</a><a href="https://example.com/a.atr">other</a>'
        d,n=inventory(html);self.assertEqual(len(d),2);self.assertEqual(n,2);self.assertIn('%23',d[0]['url'])
if __name__=='__main__':unittest.main()
