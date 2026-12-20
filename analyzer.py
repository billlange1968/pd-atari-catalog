"""Read-only Atari disk analysis. No emulator or third-party dependencies."""
from __future__ import annotations
import gzip, hashlib, io, re, struct
from dataclasses import dataclass
from pathlib import PurePosixPath

ANALYZER_VERSION = "1.0.0"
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

def dos2_chain(d,start,count,index,wide):
    if start==0 and count==0:return b""
    out=bytearray(); current=start; seen=set()
    while current:
        if current in seen: raise DiskError("cycle in file sector chain")
        seen.add(current)
        if len(seen)>count: raise DiskError("chain exceeds directory sector count")
        if current<=3 or 360<=current<=368: raise DiskError("chain points into reserved sector")
        sec=d.sector(current); high,low,n=sec[-3:]
        if n>len(sec)-3: raise DiskError("invalid sector byte count")
        if not wide and high>>2 != index: raise DiskError("directory file-number mismatch in sector link")
        out.extend(sec[:n])
        current=((high if wide else high&3)<<8)|low
    if len(seen)!=count:raise DiskError(f"chain has {len(seen)} sectors, directory says {count}")
    return bytes(out)

def read_dos2(d):
    if d.sectors<368:return None
    vtoc=d.sector(360); total=u16(vtoc,1); free=u16(vtoc,3)
    if not (2<=vtoc[0]<=80 and 0<total<=d.sectors and free<=total):return None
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
                data=dos2_chain(d,first,length,i,wide)
                files.append(file_record(path,data,length,bool(flag&32),first))
                if path.upper() in ("DOS.SYS","DUP.SYS"):system_data[path.upper()]=data
            except DiskError as ex:
                files.append(file_record(path,None,length,bool(flag&32),first,str(ex)))
                warnings.append(f"{path}: {ex}")
    try: walk(361)
    except DiskError:
        if not files:return None
        warnings.append("Directory traversal stopped at invalid entry")
    fs="MyDOS-compatible" if saw_mydos else ("DOS 2.5-compatible (enhanced density)" if enhanced else "DOS 2.x-compatible")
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

def analyze(data,fmt):
    result={"status":"error","sha256":hashlib.sha256(data).hexdigest(),"image_bytes":len(data),"files":[]}
    try:
        d=open_disk(data,fmt); result.update(sector_size=d.sector_size,sector_count=d.sectors)
        found=read_sparta(d) or read_dos2(d)
        if not found:
            result.update(status="unrecognized",filesystem="Unknown / custom",dos="Not identified",dos_evidence="No validated supported directory. May be a boot-only game, another filesystem, blank or damaged disk.",warnings=d.notes)
            return result
        fs,dos,ev,files,warnings,vol=found
        result.update(status="partial" if warnings or d.notes else "indexed",filesystem=fs,dos=dos,dos_evidence=ev,files=files,warnings=d.notes+warnings)
        if vol:result["volume"]=vol
    except (DiskError,OSError,EOFError,ValueError) as ex:result["error"]=str(ex)
    return result
