"""Validate optional measurements before showing them in the local report."""
import csv

from comparison import read
from prepare import digest


def outline_checks(root, doc, name):
    records={}
    for variant in ("uniform","endpoints"):
        suffix="-ends" if variant=="endpoints" else ""
        for steps in (2048,1024,512,256,128,64,32):
            path=root/f"health/{name}-{steps}-cubic{suffix}.json"
            if not path.exists():
                continue
            result=read(path)
            cfg=result["config"]
            if (cfg["name"]!=name or cfg["font"]!=doc["font"] or
                cfg["steps"]!=steps or cfg.get("focus",False)!=bool(suffix)
                or cfg["source"]!=digest(root/"gj/manifest.json") or not cfg["cubic"]
                or cfg["count"]!=doc["glyphs"] or cfg["count"]!=len(result["rows"])
                or not 0<=result["clear"]<=doc["glyphs"]):
                raise ValueError("outline results belong to a different export")
            records[variant]={"steps":steps,"issues":doc["glyphs"]-result["clear"]}
            break
    return records


def dense(root,doc,name):
    """Match acquisition failures against the independently generated OTF map."""
    if len(doc["inputs"])!=13:
        return None
    from editions import FOLDERS
    if name not in FOLDERS:
        return None
    folder=root/FOLDERS[name]/"gj"
    file=folder/f"{name}.json"
    trial=folder/f"{name}-summary.json"
    if not trial.exists():
        return None
    summary=read(trial)
    m=root/f"proof-{name}/mapping.csv"
    if (doc["audit"]!=digest(file) or doc["font"]!=read(file)["font"] or
        doc["selection"]!=digest(folder.parent/"selection.json") or digest(m)!=doc["mapping"]):
        raise ValueError("inconsistent multi-size font records")
    with m.open(encoding="utf-8",newline="") as stream:
        rows=list(csv.DictReader(stream))
    success=sum(int(row["structure_match_all"]) for row in rows)
    if success!=summary["all"]["acquired"] or len(rows)!=doc["glyphs"]:
        raise ValueError("acquired scores differ from exported font")
    extra={}
    for tag in ("external","heldout","transfer"):
        path=folder/f"{name}-{tag}.json"
        if not path.exists():
            continue
        detail=read(path)
        changed=set().union(*detail["changed"].values())
        if (detail["passed"]+len(changed)!=len(rows) or
            set(map(int,detail["sizes"]))&set(doc["inputs"]) or
            any(row["n"]!=len(rows) for row in detail["sizes"].values())):
            raise ValueError("wrong independent evaluation")
        extra[tag]=detail["passed"]
    return {"acquired":success,"native":summary["native512"],"extra":extra}


def measured(root):
    """Use exports only. A forecast or a pre-edit risk table is not an export."""
    result=[]
    path=root/"panels/selection.json"
    if not path.exists():
        return result
    for part in ("gj","independent","reserve","sealed","validation"):
        base=path.parent/part
        for file in base.glob("*-staged*/report.json"):
            data=read(file)
            c=data["config"]
            stats=data["summary"]
            sizes=c["sizes"]
            n=stats["n"]
            proposal=file.with_name("proposal.json")
            pixel_rule=c["policy"]=="pixels"
            plan=path.with_name("cost.json") if pixel_rule else path
            if pixel_rule:
                from panels_budget import allowance
                limit=allowance(read(path)["fixed"],c["budget"],n)
                if c["pixels"]>limit or read(plan)["parent"]!=digest(path):
                    raise ValueError("wrong supplemental pixel budget")
            elif c["additional"]!=round(c["budget"]*n):
                raise ValueError("wrong image count")
            if (c["part"]!=part or n<=0 or not 0<=stats["all"]<=stats["observed"]<=n
                or not 0<=stats["lost"]<=n-stats["all"]
                or set(map(int,data["measurements"]))!={*sizes,512} or
                c["selection"]!=digest(plan) or c["input"]!=digest(base/"seed.json") or
                sum(c["counts"])!=c["additional"]
                or c["plan"]!=digest(file.with_name("requests.csv")) or
                data["proposal"]!=digest(proposal) or read(proposal)["config"]!=c or
                data["font"]!=digest(file.with_name("local.otf")) or
                c["pixels"]!=sum(s*s*k for s,k in zip(sizes,c["counts"],strict=True)) or
                len(set().union(*data["failures"].values()))!=n-stats["all"]):
                raise ValueError("unverified trial summary")
            result.append(dict(stats,part=part,policy=c["policy"],budget=c["budget"],pixels=c["pixels"],
                               limit=c["limit"],count=c["additional"],report=file.relative_to(root).as_posix()))
    order=("gj","independent","reserve","sealed","validation")
    return sorted(result,key=lambda x:(order.index(x["part"]),x["budget"],{"fixed":0,"pixels":1,"adaptive":2}[x["policy"]],x["limit"]))

def virtuals(root):
    rows=[]
    for part in ("gj","independent","reserve","sealed","validation"):
        for name in ("reserve","robust","mean"):
            base="virtual" if name=="mean" else f"virtual-{name}"
            folder=root/base/part
            export=folder/"export.json"
            if not export.exists():
                continue
            doc=read(export)
            cfg=doc["config"]
            trial=doc["summary"]
            source=root/"panels"/part/"features.json"
            n=trial["n"]
            if (cfg["part"]!=part or cfg["model"]["recipe"]!=name or
                cfg["data"]!=digest(source) or doc["font"]!=digest(folder/"local.otf")
                or doc["proposal"]!=digest(folder/"predicted.json")
                or trial["after"]!=trial["before"]+trial["improved"]-trial["worse"]
                or (n-trial["after"])!=sum(any(x) for x in doc["failed"])
                or trial["lost"]!=sum(any(x) for x in doc["missing"])):
                raise ValueError("inconsistent virtual measurement")
            past=read(source)["failures"]
            before=n-sum(any(q[0] for q in glyph) for glyph in past)
            missing=sum(any(q[1] for q in glyph) for glyph in past)
            if before!=trial["before"] or len(past)!=n:
                raise ValueError("incorrect virtual baseline")
            rows.append(dict(trial,part=part,recipe=name,old_lost=missing,report=export.relative_to(root).as_posix()))
    return rows



def panels(root,records):
    """Only link comparisons that were built from the verified pair of exports."""
    links={}
    for name,policy in (("panel-review","adaptive"),("panel-review-pixels-4","pixels")):
        folder=root/name
        file=folder/"audit.json"
        if not file.is_file():
            continue
        doc=read(file)
        a=doc["groups"][0]
        trials={r["policy"]:r for r in records if r["part"]=="gj" and r["budget"]==4
                    and r["limit"]==.003 and r["policy"] in ("fixed",policy)}
        if (set(trials)!={"fixed",policy} or doc["source"]!=digest(root/"gj/manifest.json")
            or doc["index"]!=digest(folder/"index.html") or
            doc["exports"]!={k["report"]:digest(root/k["report"]) for k in trials.values()}
            or a["before"]!=trials["fixed"]["all"] or a["after"]!=trials[policy]["all"]
            or a["after"]!=a["before"]+a["gains"]-a["losses"]
            or a["n"]!=a["after"]+a["losses"]+a["both"] or a["n"]!=trials[policy]["n"]):
            raise ValueError("inconsistent comparison gallery")
        links[policy]={"file":name+"/index.html","counts":a}
    return links
