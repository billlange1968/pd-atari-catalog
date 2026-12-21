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
    def test_dos1(self):
        s=[bytearray(128) for _ in range(720)]
        s[359][:5]=b'\x01'+le(709)+le(708)
        s[360][:16]=b'\x40'+le(1)+le(2)+b'HELLO   TXT'
        s[1][:4]=b'HI!\x9b';s[1][-1]=0x84
        a=analyze(atr(s),'ATR')
        self.assertEqual(a['filesystem'],'Atari DOS 1-compatible')
        self.assertEqual(a['files'][0]['bytes'],4)
    def test_dos3(self):
        s=[bytearray(128) for _ in range(720)]
        s[15][14:16]=b'\x57\xa5'
        s[15][16:32]=b'\xc0HELLO   TXT'+bytes((1,0))+le(4)
        s[23][:]=bytes([0xfd]+[0xfe]*86+[0xff]*41)
        s[24][:4]=b'HI!\x9b'
        a=analyze(atr(s),'ATR')
        self.assertEqual(a['filesystem'],'Atari DOS 3-compatible');self.assertEqual(a['files'][0]['bytes'],4)
        s[23][0]=0
        self.assertEqual(analyze(atr(s),'ATR')['status'],'partial')
    def test_dos4(self):
        s=[bytearray(128) for _ in range(720)]
        s[359][0]=0x52
        s[348][:16]=bytes([0x40,1,3,8,0])+b'HELLO   TXT'
        s[0][:4]=b'HI!\x9b'
        a=analyze(atr(s),'ATR')
        self.assertEqual(a['filesystem'],'Atari DOS 4-compatible');self.assertEqual(a['files'][0]['bytes'],4)
    def test_dosxe(self):
        s=[bytearray(128) for _ in range(720)]
        def write(n,b):s[2*n-1][:]=b[:128];s[2*n][:]=b[128:]
        s[0][0]=0x58
        v=bytearray(256);v[8:10]=b'\x12\x34';write(4,v)
        label=b'\x01\x00\x12\x34';root=bytearray(256)
        root[0]=0x42;root[1:12]=b'HELLO   TXT';root[14]=4
        root[15:19]=label;root[19:21]=le(6)
        root[250:]=b'\x00\x00\x12\x34\x00\xff';write(5,root)
        mp=bytearray(256);mp[:2]=le(7);mp[250:]=label+b'\x00\x80';write(6,mp)
        data=bytearray(256);data[:4]=b'HI!\x9b';data[250:]=label+b'\x00\x00';write(7,data)
        a=analyze(atr(s),'ATR')
        self.assertEqual(a['filesystem'],'Atari DOS XE-compatible');self.assertEqual(a['files'][0]['bytes'],4)
        s[14][-1]=1
        self.assertEqual(analyze(atr(s),'ATR')['status'],'partial')
    def test_boot_candidate_and_blank(self):
        s=[bytearray(128) for _ in range(720)]
        self.assertEqual(analyze(atr(s),'ATR')['status'],'blank')
        s[0][:6]=b'\x00\x01'+le(0x700)+le(0x706)
        s[0][6:20]=b'\x4c\x06\x07\xa9\x20\x8d\x00\x04\xa2\x42\x60\x10\x11\x12'
        self.assertEqual(analyze(atr(s),'ATR')['status'],'boot_candidate')
        s[0][2:4]=le(0)
        self.assertEqual(analyze(atr(s),'ATR')['status'],'unrecognized')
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
