#!/usr/bin/env python3
"""Inventory Holmes public disk links and resume a metadata-only disk scan."""
from __future__ import annotations
import argparse, concurrent.futures as cf, datetime as dt, hashlib, json, os, random, re, sqlite3, sys, time
from collections import Counter
from html.parser import HTMLParser
from pathlib import Path, PurePosixPath
from urllib.parse import unquote, quote, urlsplit
from urllib.request import Request, urlopen
from analyzer import analyze, ANALYZER_VERSION, MAX_IMAGE

SOURCE="https://langesite.com/Holmes/index.html"
BASE="https://langesite.com/Holmes/"
FORMATS={"atr","xfd","dcm","atx","pro"}
SUPPORTED={"ATR","XFD","ATR.GZ","XFD.GZ"}
UA="HolmesAtariCatalog/1.0 (read-only preservation metadata)"
class Links(HTMLParser):
    def __init__(self):super().__init__();self.links=[]
    def handle_starttag(self,t,attrs):
        if t=="a":
            self.links.extend(v for k,v in attrs if k=="href" and v)

def fetch(url, limit=MAX_IMAGE, timeout=40):
    req=Request(url,headers={"User-Agent":UA,"Accept-Encoding":"identity"})
    with urlopen(req,timeout=timeout) as f:
        if not f.geturl().startswith(BASE):raise ValueError("Redirect outside source archive")
        b=f.read(limit+1)
        if len(b)>limit:raise ValueError("Download exceeds safety limit")
        return b

def inventory(html):
    p=Links(); p.feed(html); discs={}; all_links=set()
    for href in p.links:
        if href.startswith(BASE):
            path=unquote(href[len(BASE):])
        elif href.startswith("/Holmes/"):
            path=unquote(href[len("/Holmes/"):])
        else:continue
        if not path or path.endswith("/") or any(s in (".","..") for s in path.split("/")):continue
        url=BASE+quote(path,safe="/")
        all_links.add(url)
        name=path.rsplit("/",1)[-1]; parts=name.lower().split(".")
        fmt=parts[-1] if len(parts)>1 else ""
        if fmt=="gz" and len(parts)>2 and parts[-2] in FORMATS:fmt=parts[-2]+".gz"
        if fmt.split(".")[0] not in FORMATS:continue
        fmt=fmt.upper()
        discs[url]={"id":hashlib.sha256(url.encode()).hexdigest()[:16],"path":path,"url":url,"format":fmt}
    return sorted(discs.values(),key=lambda x:x["path"].casefold()),len(all_links)

def placeholder(d):
    if d["format"] in SUPPORTED:return dict(d,status="pending",files=[])
    return dict(d,status="unsupported",files=[],error=f"{d['format']} decoder not yet implemented")

def work(d,attempts):
    for i in range(attempts):
        try:return analyze(fetch(d["url"]),d["format"])
        except Exception as ex:
            last=str(ex)
            if i+1<attempts:time.sleep(1.5*2**i)
    return {"analysis_version":ANALYZER_VERSION,"status":"error","error":last,"files":[]}

def select_sample(items,n):
    """Deterministic, diverse pilot: prioritize a few explicit master disks, then random."""
    pins=["810 Master Disk DOS 2.0s.atr","SpartDos Games 001 -basic.atr","DOS Games 008 -basic.atr","Aura Menu 01.atr","Frogger II.atr","MyDOS","SpartaDOS","DOS 2.5","Action!","BASIC","Assembler"]
    choices=[]
    for needle in pins:
        matches=[d for d in items if needle.casefold() in d["path"].rsplit("/",1)[-1].casefold() and d not in choices]
        if matches:choices.append(matches[0])
    remaining=[d for d in items if d not in choices]
    random.Random(1979).shuffle(remaining)
    return (choices+remaining)[:n]

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--index-file",type=Path,help="Read a saved copy of the Holmes HTML index")
    ap.add_argument("--output",type=Path,default=Path("catalog.json"))
    ap.add_argument("--state",type=Path,default=Path(".catalog-state.sqlite"))
    ap.add_argument("--limit",type=int,help="Maximum unprocessed supported images to fetch this run")
    ap.add_argument("--sample",type=int,help="Select a diverse pilot of N unprocessed images, instead of alphabetical order")
    ap.add_argument("--match",help="Regular expression to restrict this run to matching archive paths (case-insensitive)")
    ap.add_argument("--inventory-only",action="store_true",help="List disk URLs without downloading images")
    ap.add_argument("--workers",type=int,default=4,choices=range(1,9),metavar="1..8")
    ap.add_argument("--attempts",type=int,default=2,choices=range(1,5))
    ap.add_argument("--retry-errors",action="store_true")
    ap.add_argument("--refresh",action="store_true",help="Discard cached analysis and re-read supported disk images")
    args=ap.parse_args()
    if args.limit is not None and args.limit<0 or args.sample is not None and args.sample<0:ap.error("limit/sample must be nonnegative")
    if args.limit is not None and args.sample is not None:ap.error("choose --limit or --sample")
    html=args.index_file.read_text(errors="replace") if args.index_file else fetch(SOURCE,64*1024*1024).decode("utf-8",errors="replace")
    items,link_count=inventory(html)
    if not items:raise SystemExit("No disk images found; refusing to overwrite catalog.")
    args.state.parent.mkdir(parents=True,exist_ok=True)
    con=sqlite3.connect(args.state)
    con.execute("create table if not exists analysis (url text primary key, version text, data text)")
    # Seed from existing output when cache is absent (allows continuation after cloning).
    if not args.refresh and args.output.exists():
        try:
            old=json.loads(args.output.read_text())
            if old.get("analyzer_version") in ("1.0.0",ANALYZER_VERSION):
                con.executemany("insert into analysis values (?,?,?) on conflict(url) do update set version=excluded.version,data=excluded.data where analysis.version!=excluded.version",[(r["url"],ANALYZER_VERSION,json.dumps({"analysis_version":old["analyzer_version"],**{k:v for k,v in r.items() if k not in ("url","id","path","format")}})) for r in old["disks"] if r.get("status") not in ("pending","unsupported")])
                con.commit()
        except (KeyError,ValueError):pass
    if args.refresh:
        con.execute("delete from analysis");con.commit()
    cached={url:json.loads(data) for url,data in con.execute("select url,data from analysis where version=?",(ANALYZER_VERSION,))}
    todo=[d for d in items if d["format"] in SUPPORTED and (d["url"] not in cached or args.retry_errors and cached[d["url"]].get("status")=="error")]
    print(f"Discovered {len(items):,} unique disk-image URLs among {link_count:,} archive file links. {len(todo):,} supported images await analysis.",flush=True)
    if args.match:todo=[d for d in todo if re.search(args.match,d["path"],re.I)]
    if args.inventory_only:todo=[]
    elif args.sample is not None:todo=select_sample(todo,args.sample)
    elif args.limit is not None:todo=todo[:args.limit]
    # Each completed result is committed independently. Ctrl+C retains progress.
    def publish():
        disks=[]
        for d in items:
            disks.append(dict(d,**cached[d["url"]]) if d["url"] in cached else placeholder(d))
        statuses=Counter(r["status"] for r in disks)
        document={"schema":1,"analyzer_version":ANALYZER_VERSION,"source":SOURCE,"generated_at":dt.datetime.now(dt.timezone.utc).isoformat(),"archive_file_links":link_count,"summary":{"disks":len(disks),"statuses":dict(statuses),"files":sum(len(r.get("files",[])) for r in disks)},"disks":disks}
        args.output.parent.mkdir(parents=True,exist_ok=True)
        tmp=args.output.with_suffix(args.output.suffix+".tmp")
        tmp.write_text(json.dumps(document,ensure_ascii=True,separators=(",",":")),encoding="utf-8")
        os.replace(tmp,args.output)
        print("Catalog published:",document["summary"],flush=True)
    publish()
    if todo:
        pool=cf.ThreadPoolExecutor(max_workers=args.workers)
        tasks={pool.submit(work,d,args.attempts):d for d in todo}
        try:
            for i,f in enumerate(cf.as_completed(tasks),1):
                d=tasks[f];analysis=f.result();cached[d["url"]]=analysis
                con.execute("insert or replace into analysis values (?,?,?)",(d["url"],ANALYZER_VERSION,json.dumps(analysis)));con.commit()
                if i%25==0 or i==len(todo):print(f"{i}/{len(todo)}: {analysis['status']} — {d['path']}",flush=True)
                if i%250==0:publish()
        except KeyboardInterrupt:
            pool.shutdown(wait=False,cancel_futures=True)
            print("Interrupted; publishing finished results.",file=sys.stderr)
        else:pool.shutdown()
        finally:publish()
    con.close()

if __name__=="__main__":main()
