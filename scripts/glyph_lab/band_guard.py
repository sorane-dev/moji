"""Independent region and identity checks for coherent group transfers."""
import argparse
from collections import Counter
import tempfile
from pathlib import Path
from axis_detail import attribution
from axis_screen import protect
from band_review import GROUP,best,score
from catalogue_pool import inspect
from catalogue_quality import baseline
from comparison import read
from metrics import save_json
from prepare import digest

COMMON={24,48,128}


def grades(row):
    tests=row["independent"]
    identity=row["identity"]
    if set(tests)!={prefix+face for prefix in ("","chrome_") for face in ("400","300","700","gothic")}:
        raise ValueError("missing rendering control")
    if set(identity)!={"24","48","128","256"}:
        raise ValueError("incomplete identity check")
    data={}
    data["identity"]=all(v[1]["margin"]>0 for v in identity.values())
    data["strict_axis"]=protect(row["axes"],True)
    data["axis"]=protect(row["axes"])
    data["clean"]=all(not v["overflow"] for v in tests.values())
    data["lost"]=sum(len(v["lost"]) for v in tests.values())
    data["gaps"]=sum(len(v["new_gap"]) for v in tests.values())
    data["penalties"]=sum(len(v["penalty"]) for v in tests.values())
    data["unsupported"]=sum(len(v["unsupported"]) for v in tests.values())
    data["restored"]=sum(len(v["restored"]) for v in tests.values())
    data["declines"]=sum(len(v["fall"]) for v in tests.values())
    for name,check in (("core",lambda k:True),("standard",lambda k:k in ("400","chrome_400"))):
        data[name]=all(not COMMON.intersection(v[g]) for k,v in tests.items() if check(k)
            for g in ("lost","overflow","penalty","new_gap","unsupported","fall"))
    data["strict"]=(data["identity"] and data["strict_axis"] and data["clean"] and not any(
        data[k] for k in ("lost","gaps","penalties","unsupported","declines")))
    data["sample"]=(data["identity"] and data["axis"] and data["clean"] and data["core"]
                    and not data["gaps"] and not data["lost"])
    return data


def merge(root,sections,*,variants=False):
    rows={}
    for label in sections:
        doc=read(root/GROUP/label)
        for r in (doc["rows"] if variants else best(doc["rows"])):
            if not r["basic"] or not r["visibly"] or r.get("approved"):
                raise ValueError("unsafe local edit")
            key=(r["id"],r["candidate"]) if variants else r["id"]
            if key not in rows or score(rows[key])<score(r):
                rows[key]={**r,"source":label}
    return sorted(rows.values(),key=score,reverse=True)


def run(root,out,sections,*,limit=None,variants=False):
    candidates=merge(root,sections,variants=variants)[:limit]
    previous=baseline(root)["rows"]
    folder=root/GROUP/out
    folder.mkdir(exist_ok=True)
    stamp={label:digest(root/GROUP/label) for label in sections}
    if not candidates:
        raise ValueError("no candidates")
    for j in range(0,len(candidates),160):
        chosen=candidates[j:j+160]
        file=folder/f"test-{j:05}.json"
        if file.exists():
            data=read(file)
            if (data["source"]!=stamp or [(q["id"],q["candidate"]) for q in chosen]!=
                [(q["id"],q["candidate"]) for q in data["rows"]]):
                raise ValueError("changed review group")
            candidates[j:j+len(chosen)]=data["rows"]
            continue
        # Compare to the released catalogue in the independent test.
        audit=[dict(id=row["id"],master=row["i"],candidate=row["candidate"],
                    original=previous[row["i"]]["program"]) for row in chosen]
        with tempfile.TemporaryDirectory(dir=folder) as sub:
            inspect(root,audit,Path(sub),regional=True)
        axes=attribution(root,audit)
        for row,control,axis in zip(chosen,audit,axes,strict=True):
            if axis["id"]!=row["id"]:
                raise ValueError("axis identity mismatch")
            row.update(independent=control["independent"],identity=control["identity"],axes=axis["delta"])
            row["review"]=grades(row)
        save_json(file,dict(source=stamp,rows=chosen))
    counts={k:sum(v["review"][k] for v in candidates) for k in candidates[0]["review"]}
    print("reviewed",out,len(candidates),counts,flush=True)
    save_json(folder/"screen.json",dict(source=stamp,counts=counts,rows=candidates))
    for k in ("strict","sample","standard"):
        result=best(v for v in candidates if v["review"][k])
        print(k,len(result),[r["id"] for r in result[:12]],flush=True)
        save_json(folder/f"{k}.json",dict(source=digest(folder/"screen.json"),rows=result))


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("root",type=Path)
    p.add_argument("out")
    p.add_argument("sections",nargs="+")
    p.add_argument("--limit",type=int)
    p.add_argument("--variants",action="store_true")
    a=p.parse_args()
    run(a.root,a.out,a.sections,limit=a.limit,variants=a.variants)
