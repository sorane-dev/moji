"""Observe the actual process's DRM engine counters on Linux. No root needed."""
import argparse
import json
import subprocess
import time
from pathlib import Path


def sample(pid):
    clients={}
    for path in Path("/proc",str(pid),"fdinfo").glob("*"):
        try:
            values=dict(line.split(":",1) for line in path.read_text().splitlines() if ":" in line)
        except (OSError,UnicodeDecodeError):
            continue
        if values.get("drm-driver","").strip()!="amdgpu" or "drm-client-id" not in values:
            continue
        def number(k,unit):
            parts=values.get(k,"").split()
            return int(parts[0]) if len(parts)==2 and parts[1]==unit else 0
        bdf=values["drm-pdev"].strip()
        name=bdf+"/"+values["drm-client-id"].strip()
        engines={k[11:]:number(k,"ns") for k in values if k.startswith("drm-engine-")}
        clients[name]={"ns":engines,"kib":number("drm-resident-vram","KiB")}
    return {"pid":pid,"time":time.time(),"clock":time.monotonic_ns(),"clients":clients}


def observe(pid,out,alive,period):
    while alive():
        item=sample(pid)
        if item["clients"]:
            out.write(json.dumps(item)+"\n")
            out.flush()
        time.sleep(period)


def summarize(items):
    stats={}
    for row in items:
        for k,v in row["clients"].items():
            stats.setdefault((row["pid"],k),[]).append((row["clock"],v))
    result=[]
    for (pid,name),data in stats.items():
        if len(data)<2:
            continue
        (start,a),(end,b)=data[0],data[-1]
        if end<=start:
            raise ValueError("nonpositive observation period")
        elapsed={k:b["ns"][k]-a["ns"].get(k,0) for k in b["ns"]}
        if any(v<0 for v in elapsed.values()):
            raise ValueError("DRM counter decreased")
        result.append({"pid":pid,"client":name,"samples":len(data),"seconds":(end-start)/1e9,
            "engine_seconds":{k:v/1e9 for k,v in elapsed.items()},
            "engine_percent":{k:100*v/(end-start) for k,v in elapsed.items()},
            "peak_resident_mib":max(d["kib"] for _,d in data)/1024})
    return result


def main():
    p=argparse.ArgumentParser()
    p.add_argument("file",type=Path)
    p.add_argument("--pid",type=int)
    p.add_argument("--period",type=float,default=1)
    p.add_argument("--run",nargs=argparse.REMAINDER)
    a=p.parse_args()
    if a.period<=0 or a.pid and a.run:
        p.error("invalid observation")
    status=0
    if a.pid or a.run:
        with a.file.open("x") as stream:
            if a.run:
                with subprocess.Popen(a.run) as child:
                    observe(child.pid,stream,lambda:child.poll() is None,a.period)
                    status=child.wait()
            else:
                observe(a.pid,stream,lambda:Path("/proc",str(a.pid)).exists(),a.period)
    print(json.dumps(summarize([json.loads(t) for t in a.file.read_text().splitlines() if t]),indent=2))
    return status


if __name__=="__main__":
    raise SystemExit(main())
