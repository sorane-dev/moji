"""Summarize process-specific DRM counters separately from card-wide snapshots.

An observation covers only the interval until the next sample (max 6s).
Resolve concurrent monitors by the newest file, without double counting.
No CPU-only gap is filled or counted as idle GPU time.
"""
import argparse
from datetime import datetime,timezone,timedelta
import json
from pathlib import Path
from statistics import mean,median

from gpu_observe import summarize

ZONE=timezone(timedelta(hours=9))


def samples(path):
    for line in path.read_text().splitlines():
        if not line:
            continue
        t,load,vram,junction,power=map(int,line.split())
        yield t,load,vram,junction,power


def intervals(paths,*,start=0,stop=None):
    pool={}
    discarded=0
    duplicates=0
    for f in sorted(paths,key=lambda p:(p.stat().st_mtime_ns,p.name)):
        rows=list(samples(f))
        for row,nxt in zip(rows,rows[1:]):
            t,busy,vram,temp,power=row
            u=nxt[0]
            if t<start or stop is not None and t>=stop:
                continue
            if not 0<u-t<=6 or not 0<=busy<=100:
                discarded+=1
                continue
            until=u if stop is None else min(u,stop)
            for i in range(t,until):
                duplicates+=int(i in pool)
                pool[i]=(busy,vram,temp,power)
    if not pool:
        return {}
    first,last=min(pool),max(pool)+1
    values=[v[0] for v in pool.values()]
    return {"start_jst":datetime.fromtimestamp(first,ZONE).isoformat(),
        "end_jst":datetime.fromtimestamp(last,ZONE).isoformat(),
        "window_s":last-first,"sampled_s":len(pool),"missing_s":last-first-len(pool),
        "invalid_intervals":discarded,"duplicate_s":duplicates,
        "mean_busy":mean(values),"median_busy":median(values),
        "at_least_90_percent":100*sum(q>=90 for q in values)/len(values),
        "card_peak_gib":max(a[1] for a in pool.values())/(1<<30),
        "peak_junction_c":max(a[2] for a in pool.values())/1000}


def main():
    p=argparse.ArgumentParser()
    p.add_argument("root",type=Path)
    p.add_argument("--start",type=int,default=0)
    p.add_argument("--stop",type=int)
    p.add_argument("--save",type=Path)
    a=p.parse_args()
    sensors=intervals(a.root.glob("*-gpu.tsv"),start=a.start,stop=a.stop)
    processes={}
    for file in sorted(a.root.glob("*-drm.jsonl")):
        rows=[json.loads(line) for line in file.read_text().splitlines() if line]
        result=summarize(x for x in rows if x["time"]>=a.start and
            (a.stop is None or x["time"]<a.stop))
        if result:
            processes[file.stem[:-4]]=result
    s=json.dumps({"card":sensors,"clients":processes},indent=2)
    if a.save:
        a.save.write_text(s+"\n")
    print(s)


if __name__=="__main__":
    main()
