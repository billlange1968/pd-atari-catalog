"""Read-only Atari disk analysis. No emulator or third-party dependencies."""
from __future__ import annotations
import gzip, hashlib, io, re, struct
from dataclasses import dataclass
from pathlib import PurePosixPath

ANALYZER_VERSION = "1.1.0"
MAX_IMAGE = 32 * 1024 * 1024
MAX_FILES = 10000

def u16(b, n=0): return int.from_bytes(b[n:n+2], "little")
def u24(b, n=0): return int.from_bytes(b[n:n+3], "little")

class DiskError(ValueError): pass

@dataclass
class Disk:
    raw: bytes
    sector_size: int
    sectors: int
    short_boot: bool
    fmt: str
    notes: list
    def sector(self,n):
        if not 1 <= n <= self.sectors: raise DiskError(f"sector {n} out of range")
        if self.short_boot and n<=3: off, size = (n-1)*128,128
        elif self.short_boot: off,size=384+(n-4)*self.sector_size,self.sector_size
        else: off,size=(n-1)*self.sector_size,self.sector_size
        d=self.raw[off:off+size]
        if len(d)!=size: raise DiskError(f"sector {n} truncated")
        return d

def open_disk(data, fmt):
    notes=[]
    if fmt.endswith(".GZ"):
        with gzip.GzipFile(fileobj=io.BytesIO(data)) as f: data=f.read(MAX_IMAGE+1)
        fmt=fmt[:-3]
        if len(data)>MAX_IMAGE: raise DiskError("Expanded image exceeds safety limit")
    if fmt=="ATR":
        if len(data)<16 or data[:2]!=b"\x96\x02": raise DiskError("Invalid ATR header")
        size=u16(data,4)
        if size not in (128,256,512): raise DiskError(f"unsupported ATR sector size {size}")
        declared=(u16(data,2)+(u16(data,6)<<16))*16
        raw=data[16:]
        if declared!=len(raw): notes.append(f"Header declares {declared} bytes; actual payload {len(raw)} bytes")
        if size==128 and len(raw)%128==0: short=False; sectors=len(raw)//128
        elif size>128 and len(raw)>=384 and (len(raw)-384)%size==0:
            short=True; sectors=3+(len(raw)-384)//size
        elif size>128 and len(raw)%size==0:
            short=False; sectors=len(raw)//size; notes.append("All sectors stored at full sector size (nonstandard ATR)")
        else: raise DiskError("Payload does not align to sectors")
    elif fmt=="XFD":
        raw=data
        if len(raw) in (92160,133120): size,short,sectors=128,False,len(raw)//128
        elif len(raw) in (183936,368256): size,short,sectors=256,True,3+(len(raw)-384)//256
        elif len(raw) in (184320,368640): size,short,sectors=256,False,len(raw)//256
        else: raise DiskError("Unrecognized XFD geometry (headerless image)")
    else: raise DiskError(f"Decoder not implemented for {fmt}")
    if not 3<=sectors<=65535: raise DiskError("Sector count outside supported range")
    return Disk(raw,size,sectors,short,fmt,notes)

def namepart(b):
    return b.decode("ascii",errors="replace").rstrip(" \x00")
def fname(b):
    n,x=namepart(b[:8]),namepart(b[8:11])
    return n + ("."+x if x else "")
def plausible_name(b):
    if len(b)!=11 or not b[:8].strip(b" "): return False
    allowed=b"ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789_!#$%&'()+-@^~{}[]"
    return all(c==32 or c in allowed for c in b)

def is_basic(data):
    if len(data)<14: return False
    a,vn,ve,vv,st,cur,end=struct.unpack_from("<7H",data)
    return a==0 and 256<=vn<=264 and vn<=ve<vv<=st<=end and (st-vv)%8==0 and end-vn+14==len(data)

def is_xex(b):
    if len(b)<7 or b[:2]!=b"\xff\xff": return False
    i=2; n=0
    while i<len(b):
        while b[i:i+2]==b"\xff\xff": i+=2
        if i+4>len(b): return False
        lo,hi=struct.unpack_from("<HH",b,i); i+=4
        if hi<lo: return False
        i+=hi-lo+1; n+=1
        if i>len(b):return False
    return n>0 and i==len(b)

def text_sample(b):
    if not b: return None
    s=b[:8192]
    allowed=sum(c in (9,10,13,0x9b) or 32<=c<=126 for c in s)
    if allowed/len(s)<0.92 or not any(c in s for c in (10,13,0x9b)): return None
    return s.replace(b"\x9b",b"\n").decode("ascii","replace").upper()

def classify(path,data):
    name=path.rsplit("/",1)[-1].upper(); ext=name.rsplit(".",1)[-1] if "." in name else ""
    if name in ("DOS.SYS","DUP.SYS","DOS2.SYS","AUTORUN.SYS") or ext=="DOS":
        return "DOS / system","medium","conventional system filename"
    if data is not None:
        if not data: return "Empty file","high","zero bytes"
        if is_basic(data): return "Atari BASIC (tokenized)","high","validated SAVE-format pointer table"
        if is_xex(data): return "Executable / machine code","high","validated Atari segmented binary"
        t=text_sample(data)
        if t:
            if re.search(r"(?m)^\s*\d+\s*(?:PRINT|REM|GOTO|GOSUB|FOR|IF|LET|DIM|GRAPHICS|POKE|INPUT|DATA|\?)\b",t):
                return "BASIC (listing)","high","numbered BASIC statements"
            if re.search(r"(?m)^\s*(?:PROC|FUNC|MODULE|BYTE|CARD|INT)\s+[A-Z]",t) and re.search(r"\b(?:RETURN|PROC|FUNC|FI|OD)\b",t):
                return "ACTION! source","high" if ext=="ACT" else "medium","ACTION!-style declarations and statements"
            if len(re.findall(r"(?m)^\s*(?:[A-Z_][\w]*[: ]\s+)?(?:LDA|LDX|LDY|STA|STX|STY|JMP|JSR|RTS|BNE|BEQ|ADC|SBC|ORG|\.BYTE|\.WORD|\.ORG)\b",t))>=2:
                return "Assembly source","high","multiple 6502 mnemonics or assembler directives"
            if ext in ("ACT","ASM","M65","MAC","S","SRC","C","H","PAS","FTH","FOR","LOG","BAS","LST"):
                typ={"ACT":"ACTION! source","ASM":"Assembly source","M65":"Assembly source","MAC":"Assembly source","S":"Assembly source","SRC":"Source (language uncertain)","C":"C source","H":"C header","PAS":"Pascal source","FTH":"Forth source","FOR":"FORTRAN source","LOG":"Logo source","BAS":"BASIC (listing)","LST":"Listing (language uncertain)"}[ext]
                return typ,"medium","text content and filename extension"
            return "Text / documentation","high","printable text with ASCII / ATASCII line endings"
        if data[:4]==b"PK\x03\x04" or data[:2]==b"\x1f\x8b": return "Archive / compressed","high","archive header"
    exts={
       "BAS":"BASIC (unverified)","ACT":"ACTION! (unverified)","ASM":"Assembly (unverified)","M65":"Assembly (unverified)","MAC":"Assembly (unverified)","SRC":"Source (language uncertain)","LST":"Listing (language uncertain)",
       "TXT":"Text (unverified)","DOC":"Documentation (unverified)","ASC":"Text (unverified)","COM":"Executable (unverified)","XEX":"Executable (unverified)","EXE":"Executable (unverified)","OBJ":"Object code (unverified)","BIN":"Binary / data","DAT":"Data","PIC":"Graphics","GR8":"Graphics","GR9":"Graphics","MIC":"Graphics","GIF":"Graphics","FNT":"Font","CHR":"Font","SAP":"Music / sound","AMS":"Music / sound","CMC":"Music / sound","RMT":"Music / sound","ARC":"Archive / compressed","ZIP":"Archive / compressed","DCM":"Disk archive","ATR":"Disk image","XFD":"Disk image","SYS":"System file (unverified)","C":"C source (unverified)","PAS":"Pascal (unverified)"
    }
    return (exts[ext],"low","filename extension only") if ext in exts else ("Unknown","unknown","no reliable signature")

def file_record(path, data, sectors=None, locked=False, start=None, error=None, declared=None):
    typ,confidence,evidence=classify(path,data)
    r={"path":path,"type":typ,"confidence":confidence,"evidence":evidence,"bytes":len(data) if data is not None else declared,"sectors":sectors,"locked":locked,"start":start}
    if error:r["warning"]=error
    return r

def dos2_chain(d,start,count,index,wide,legacy=False):
    if start==0 and count==0:return b""
    out=bytearray(); current=start; seen=set()
    while current:
        if current in seen: raise DiskError("cycle in file sector chain")
        seen.add(current)
        if len(seen)>count: raise DiskError("chain exceeds directory sector count")
        if current<=(1 if legacy else 3) or 360<=current<=368: raise DiskError("chain points into reserved sector")
        sec=d.sector(current); high,low,n=sec[-3:]
        if legacy:
            if ((high&3)<<8)|low:
                if n&0x80 or n!=((len(seen)-1)&0x7f): raise DiskError("DOS 1 sequence mismatch")
                n=len(sec)-3
            else:
                if not n&0x80: raise DiskError("DOS 1 final byte-count flag missing")
                n &= 0x7f
        if n>len(sec)-3: raise DiskError("invalid sector byte count")
        if not wide and high>>2 != index: raise DiskError("directory file-number mismatch in sector link")
        out.extend(sec[:n])
        current=((high if wide else high&3)<<8)|low
    if len(seen)!=count:raise DiskError(f"chain has {len(seen)} sectors, directory says {count}")
    return bytes(out)

def read_dos2(d):
    if d.sectors<368:return None
    vtoc=d.sector(360); total=u16(vtoc,1); free=u16(vtoc,3)
    legacy=d.sectors==720 and d.sector_size==128 and vtoc[0]==1 and total==709 and free<=total
    if not legacy and not (2<=vtoc[0]<=80 and 0<total<=d.sectors and free<=total):return None
    enhanced=d.sector_size==128 and d.sectors==1040 and vtoc[0]==2 and total in (707,1010,1011)
    files=[]; warnings=[]; visited=set(); saw_mydos=vtoc[0]>2 or (d.sectors==720 and total==708)
    system_data={}
    def walk(start,prefix="",depth=0):
        nonlocal saw_mydos
        if depth>16 or start in visited:raise DiskError("directory depth or cycle")
        visited.add(start)
        for i in range(64):
            sec=d.sector(start+i//8)
            e=sec[(i%8)*16:(i%8+1)*16]
            flag=e[0]
            if flag==0: break
            if flag&0x80:continue
            subdir=flag&0x10 and flag&~0x30==0
            regular=bool(flag&0x40 and not flag&1) or bool(enhanced and flag in (0x03,0x23))
            if legacy:
                subdir=False
                regular=flag in (0x40,0x60)
            if not(subdir or regular):
                warnings.append(f"Skipped unrecognized/open directory entry at {start}:{i}");continue
            if not plausible_name(e[5:16]): raise DiskError("invalid active directory filename")
            length,first=u16(e,1),u16(e,3); path=prefix+fname(e[5:16])
            if subdir:
                saw_mydos=True
                if length!=8 or not 4<=first<=d.sectors-7:
                    warnings.append(f"{path}: invalid subdirectory locator");continue
                try:walk(first,path+"/",depth+1)
                except DiskError as ex:warnings.append(f"{path}: {ex}")
                continue
            if len(files)>=MAX_FILES: raise DiskError("file limit exceeded")
            wide=bool(flag&4); saw_mydos|=wide
            try:
                data=dos2_chain(d,first,length,i,wide,legacy)
                files.append(file_record(path,data,length,bool(flag&32),first))
                if path.upper() in ("DOS.SYS","DUP.SYS"):system_data[path.upper()]=data
            except DiskError as ex:
                files.append(file_record(path,None,length,bool(flag&32),first,str(ex)))
                warnings.append(f"{path}: {ex}")
    try: walk(361)
    except DiskError:
        if not files:return None
        warnings.append("Directory traversal stopped at invalid entry")
    fs="Atari DOS 1-compatible" if legacy else "MyDOS-compatible" if saw_mydos else ("DOS 2.5-compatible (enhanced density)" if enhanced else "DOS 2.x-compatible")
    # A DOS-compatible disk filesystem is not a proof of a particular resident DOS.
    dos="DOS.SYS present — version unknown" if any(f["path"].upper()=="DOS.SYS" for f in files) else "No DOS.SYS found"
    labels=[(b"MYDOS","MyDOS"),(b"SPARTADOS","SpartaDOS"),(b"SMARTDOS","SmartDOS"),(b"DOS 2.5","Atari DOS 2.5"),(b"DOS 2.0","Atari DOS 2.0"),(b"DOS 2.0S","Atari DOS 2.0S"),(b"BIBODOS","BiboDOS"),(b"TURBODOS","TurboDOS"),(b"XDOS","XDOS")]
    evidence="Root directory inspected"
    for name,data in system_data.items():
        upper=data.upper()
        # Visible version labels are evidence, never inferred just from a disk filename.
        for sig,label in sorted(labels,key=lambda a:-len(a[0])):
            if sig in upper:
                dos=label+" (system-file label)";evidence=f"Found {sig.decode()} in {name}";break
        if evidence.startswith("Found"):break
    if legacy:
        if not files and free!=total:return None
        evidence="DOS 1 VTOC and legacy sector sequence"
        if any(f["path"].upper()=="DOS.SYS" for f in files):dos="DOS 1-compatible system file present"
    return fs,dos,evidence,files,warnings,None

def read_sparta(d):
    b=d.sector(1); main=u16(b,9); total=u16(b,11)
    if b[32] not in (0x11,0x20,0x21) or total!=d.sectors or b[31]!=(d.sector_size%256) or not 4<=main<=d.sectors or u16(b,13)>total or not b[15]:return None
    def map_bytes(first,length):
        if length==0: return b""
        if not first or length>MAX_IMAGE:raise DiskError("invalid sector map or file length")
        out=bytearray(); m=first; prev=0; seen=set()
        while len(out)<length:
            if not m or m in seen:raise DiskError("missing or cyclic sector map")
            seen.add(m); sec=d.sector(m)
            if u16(sec,2)!=prev:raise DiskError("sector map backlink mismatch")
            for pos in range(4,len(sec)-1,2):
                n=u16(sec,pos)
                out.extend(d.sector(n) if n else bytes(d.sector_size))
                if len(out)>=length:break
            prev,m=m,u16(sec)
        return bytes(out[:length])
    files=[];warnings=[];visited=set(); boot=u16(b,40);bootfile=None
    def walk(m,prefix="",depth=0,parent=0):
        nonlocal bootfile
        if depth>16 or m in visited:raise DiskError("directory depth or cycle")
        visited.add(m)
        head=map_bytes(m,23); length=u24(head,3)
        if u16(head,1)!=parent or length<23 or length%23:raise DiskError("invalid SpartaDOS directory header")
        data=map_bytes(m,length)
        for i in range(23,len(data),23):
            e=data[i:i+23]; flag=e[0]
            if not flag: break
            if not flag&8 or flag&16:continue
            if not plausible_name(e[6:17]):raise DiskError("invalid SpartaDOS filename")
            ptr,size=u16(e,1),u24(e,3);path=prefix+fname(e[6:17])
            if flag&32:
                try:walk(ptr,path+"/",depth+1,m)
                except DiskError as ex:warnings.append(f"{path}: {ex}")
                continue
            if len(files)>=MAX_FILES: raise DiskError("file limit exceeded")
            try: record=file_record(path,map_bytes(ptr,size),None,bool(flag&1),ptr)
            except DiskError as ex:
                record=file_record(path,None,None,bool(flag&1),ptr,str(ex),size);warnings.append(f"{path}: {ex}")
            day,month,year=e[17:20]
            if 1<=day<=31 and 1<=month<=12:record["date"]=f"{day:02}/{month:02}/{year:02}"
            files.append(record)
            if boot and ptr==boot:bootfile=path
    try:walk(main)
    except DiskError:
        if not files:return None
        warnings.append("Directory traversal stopped at invalid entry")
    fs="SpartaDOS-compatible (format "+("1.1" if b[32]==0x11 else "2.x / 3.x / X")+")"
    dos=f"SpartaDOS-compatible boot file: {bootfile}" if bootfile else ("Boot file reference unresolved" if boot else "No SpartaDOS boot file configured")
    return fs,dos,f"Validated sector map and root directory; format byte 0x{b[32]:02X}",files,warnings,namepart(b[22:30])

# DOS 3: directory sectors 16–23, FAT 24, 1K allocation blocks.
# Atari DOS 3 System Reference Manual and atari_disk format notes.
def read_dos3(d):
    if d.sector_size!=128 or d.sectors not in (720,1040):return None
    directory=b"".join(d.sector(n) for n in range(16,24))
    blocks=directory[14]
    if directory[15]!=0xA5 or directory[:14]!=bytes(14) or blocks not in (87,127) or blocks>(d.sectors-24)//8:return None
    fat=d.sector(24)
    if any(v not in (0xFD,0xFE,0xFF) and v>=blocks for v in fat[:blocks]):return None
    if any(v!=0xFF for v in fat[blocks:]):return None
    files=[];warnings=[];used=set()
    for i in range(16,len(directory),16):
        e=directory[i:i+16];flag=e[0]
        if not flag:break
        if flag==0x80:continue
        if flag not in (0xC0,0xE0) or not plausible_name(e[1:12]):return None
        path=fname(e[1:12]);count,first=e[12:14];length=u16(e,14)
        while count and length<=(count-1)*1024 and length+65536<=count*1024:length+=65536
        try:
            if not count:
                if length:raise DiskError("nonzero DOS 3 size with no blocks")
                data=b""
            else:
                if not (count-1)*1024 < length <= count*1024:raise DiskError("invalid DOS 3 size")
                current=first;seen=set();out=bytearray()
                for j in range(count):
                    if current>=blocks or current in seen or current in used:raise DiskError("invalid/shared DOS 3 block")
                    seen.add(current)
                    for n in range(25+current*8,33+current*8):out.extend(d.sector(n))
                    current=fat[current]
                if current!=0xFD:raise DiskError("DOS 3 chain has no final block")
                used.update(seen);data=bytes(out[:length])
            files.append(file_record(path,data,count*8,bool(flag&0x20),25+first*8))
        except DiskError as ex:
            warnings.append(f"{path}: {ex}")
            files.append(file_record(path,None,count*8,bool(flag&0x20),25+first*8,str(ex),length))
    dos="Atari DOS 3 system files present" if any(f["path"]=="FMS.SYS" for f in files) else "No DOS version confirmed"
    return "Atari DOS 3-compatible",dos,"Validated DOS 3 directory header and allocation table",files,warnings,None

# DOS Four Technical Reference Manual: initial support for 720-sector
# 0x52 mode (six sectors per block), tested against the Holmes collection.
def read_dos4(d):
    if (d.sector_size,d.sectors)!=(128,720):return None
    fat=d.sector(360)
    if fat[0]!=0x52 or any(fat[i] for i in (4,6,7)):return None
    def valid(n):return 8<=n<=127 and n not in (66,67)
    allocated=set()
    for head,count in ((fat[1],fat[3]),(fat[2],fat[5])):
        for _ in range(count):
            if not valid(head) or head in allocated:return None
            allocated.add(head);head=fat[head]
        if head:return None
    directory=b"".join(d.sector(n) for n in range(349,360))
    files=[];warnings=[]
    for i in range(0,len(directory),16):
        e=directory[i:i+16];flag=e[0]
        if not flag:break
        if flag==0x80:continue
        if flag not in (0x40,0x60) or e[4]!=0 or not plausible_name(e[5:16]):return None
        name=fname(e[5:16]);count,offset,head=e[1:4]
        if not count or not valid(head) or offset>=128:return None
        current=head;seen=set();out=bytearray()
        try:
            for j in range(count):
                if not valid(current) or current in seen or current in allocated:raise DiskError("invalid/shared DOS 4 block")
                seen.add(current);nxt=fat[current]
                last=j==count-1
                if last and nxt>=6:raise DiskError("invalid DOS 4 final-sector offset")
                for k in range(nxt+1 if last else 6):out.extend(d.sector(1+(current-8)*6+k))
                current=nxt
            allocated.update(seen)
            data=bytes(out[:len(out)-128+offset+1])
            files.append(file_record(name,data,(len(data)+127)//128,bool(flag&32),1+(head-8)*6))
        except DiskError as ex:
            warnings.append(f"{name}: {ex}")
            files.append(file_record(name,None,count*6,bool(flag&32),1+(head-8)*6,str(ex)))
    if not files or not any("warning" not in f for f in files):return None
    dos="DOS 4 system file present" if any(f["path"]=="QDOS.SYS" for f in files) else "No DOS version confirmed"
    return "Atari DOS 4-compatible",dos,"Validated DOS 4 directory and block chains (720-sector mode 0x52)",files,warnings,None

# DOS XE Owner's Manual: 256-byte logical blocks, sector label validation.
# Root directory only; unsupported subdirectories produce a partial result.
def read_dosxe(d):
    if d.sector_size not in (128,256) or d.sectors<12 or d.sector(1)[0]!=0x58:return None
    def block(n):
        if n<4:raise DiskError("DOS XE reserved block")
        return d.sector(n*2)+d.sector(n*2+1) if d.sector_size==128 else d.sector(n)
    try:vtoc=block(4);root=block(5)
    except DiskError:return None
    vol=vtoc[8:10]
    if vol[0]==vol[1] or root[250:254]!=b"\0\0"+vol or root[254:]!=b"\0\xff":return None
    files=[];warnings=[];seen=set();claimed=set()
    current=5
    for seq in range(256):
        if not current:break
        if current in seen or current in claimed:warnings.append("DOS XE cyclic/shared directory");break
        seen.add(current)
        try:dr=block(current)
        except DiskError as ex:warnings.append(str(ex));break
        if dr[250:256]!=b"\0\0"+vol+bytes((seq,255)):
            warnings.append("DOS XE directory label mismatch");break
        for off in range(0,245,49):
            e=dr[off:off+49];flag=e[0]
            if flag in (0,0x80):continue
            if not flag&0x40 or flag&0x80 or not plausible_name(e[1:12]):
                warnings.append("Skipped unrecognized DOS XE directory entry");continue
            name=fname(e[1:12]);label=e[15:19]
            if flag&0x30:
                warnings.append(f"{name}: DOS XE subdirectory not traversed");continue
            full=u16(e,12);last=e[14];length=full*250+last
            sectors=full+bool(last);maps=[u16(e,k) for k in range(19,43,2) if u16(e,k)]
            try:
                if label[2:4]!=vol or last>250 or len(maps)!=(sectors+124)//125:raise DiskError("invalid DOS XE directory size/map")
                data=bytearray();local=set();pos=0
                for mseq,m in enumerate(maps):
                    if m in local or m in seen or m in claimed:raise DiskError("shared DOS XE map block")
                    local.add(m);mp=block(m)
                    if mp[250:254]!=label or not 0x80<=mp[255]<0xFF:raise DiskError("DOS XE map label mismatch")
                    for k in range(0,250,2):
                        if pos>=sectors:break
                        n=u16(mp,k)
                        if n in local or n in seen or n in claimed:raise DiskError("shared DOS XE data block")
                        local.add(n);sec=block(n)
                        if sec[250:]!=label+pos.to_bytes(2,"little"):raise DiskError("DOS XE data label mismatch")
                        data.extend(sec[:250]);pos+=1
                if pos!=sectors:raise DiskError("incomplete DOS XE file map")
                claimed.update(local)
                files.append(file_record(name,bytes(data[:length]),None,None,maps[0] if maps else 0))
            except DiskError as ex:
                warnings.append(f"{name}: {ex}")
                files.append(file_record(name,None,None,None,maps[0] if maps else 0,str(ex),length))
        current=u16(dr,248)
    else:warnings.append("DOS XE directory chain limit reached")
    dos="DOS XE system file present" if any(f["path"]=="DOSXE.SYS" for f in files) else "No DOS version confirmed"
    return "Atari DOS XE-compatible",dos,"Validated DOS XE boot marker, VTOC volume and directory labels; root directory support",files,warnings,None

def boot_evidence(d):
    # Atari OS six-byte disk boot header (zero count means 256).
    # Conservative candidate detection, never a claim of successful boot.
    b=d.sector(1)
    count=b[1] or 256;load=u16(b,2);init=u16(b,4)
    end=load+count*128
    if b[0] not in (0,1,0x80) or count>d.sectors or not (0x400<=load<end<=0xD000) or not 0x400<=init<0xD000:return None
    if b[6] not in (0x4C,0x20,0x78,0xA9,0xA2,0xA0,0xAD,0xAE,0xAC,0xD8,0x18,0x38,0x58,0xBA,0xCA,0xEA):return None
    if len(set(b[6:]))<8:return None
    return {"sectors":count,"load":f"0x{load:04X}","init":f"0x{init:04X}","entry_opcode":f"0x{b[6]:02X}"}

def analyze(data,fmt):
    result={"analysis_version":ANALYZER_VERSION,"status":"error","sha256":hashlib.sha256(data).hexdigest(),"image_bytes":len(data),"files":[]}
    try:
        d=open_disk(data,fmt); result.update(sector_size=d.sector_size,sector_count=d.sectors)
        found=read_dosxe(d) or read_sparta(d) or read_dos3(d) or read_dos4(d) or read_dos2(d)
        if not found:
            if not any(d.raw):
                result.update(status="blank",filesystem="No filesystem detected",dos="Not identified",dos_evidence="Every payload byte is zero; no program or directory detected.",warnings=d.notes)
                return result
            boot=boot_evidence(d)
            if boot:
                result.update(status="boot_candidate",filesystem="No supported directory detected",dos="Not identified",dos_evidence="Plausible Atari boot header and entry opcode; boot not tested in an emulator.",boot=boot,warnings=d.notes)
                return result
            result.update(status="unrecognized",filesystem="Unknown / custom",dos="Not identified",dos_evidence="No validated supported directory. May be a boot-only game, another filesystem, blank or damaged disk.",warnings=d.notes)
            return result
        fs,dos,ev,files,warnings,vol=found
        result.update(status="partial" if warnings or d.notes else "indexed",filesystem=fs,dos=dos,dos_evidence=ev,files=files,warnings=d.notes+warnings)
        if vol:result["volume"]=vol
    except (DiskError,OSError,EOFError,ValueError) as ex:result["error"]=str(ex)
    return result
