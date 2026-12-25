"""Generate an offline proof using the original unsubsetted OTC members."""

import argparse
import json
from base64 import b64encode
from pathlib import Path
from shutil import copyfile

from arc_build import GROUPS, SOURCE, title
from arc_duo_study import DUO
from arc_pango import roster
from compact_collection import inspect
from fit_roster import require
from fontTools.ttLib import TTFont
from pan_plan import digest, read

LAB = Path(__file__).resolve().parent
LOCAL = """
// Optional preloading for a loopback-only private proof.
if(['localhost','127.0.0.1','[::1]'].includes(location.hostname)){
  localStyles=new Set(__ENABLE_DUO__?styles:['Mincho','Gothic']);
  const params=new URLSearchParams(location.search);
  const selected=localStyles.has(params.get('style'))?params.get('style'):'Mincho';
  if(params.get('w'))element('w').value=params.get('w');
  if(params.get('px'))element('px').value=params.get('px');
  const selectedCode=params.get('gj')?.replace(/^gj/i,'');
  const ch=selectedCode&&gj.has(Number(selectedCode))?gjChar(Number(selectedCode)):chars(params.get('ch')||'')[0];
  if(ch){
    element('text').value='戸籍の氏名「'+ch+'」と住民票を照合する。';
    focusOn(ch);
  }
  autoHint=['1','normal','light'].includes(params.get('hint'));
  if(params.get('hint')==='light')element('hintStyle').value='light';
  if(autoHint)element('proofSize').value='24';
  if(["12","14","16","18","20","24","28","32","40","48","64","96","128"].includes(params.get('proof')))element('proofSize').value=params.get('proof');
  const preload=(kind,withOld)=>Object.values(catalog)
    .filter(b=>b.style===kind&&(!b.old||withOld)&&!registered.has(id(kind,b.old)));
  localLoad=(kind,withOld)=>load(preload(kind,withOld).map(b=>({name:b.name,size:b.bytes,arrayBuffer:async()=>{
    const r=await fetch('./'+b.name);
    if(!r.ok)throw Error('ローカルのOTCがありません。');
    return r.arrayBuffer();
  }})));
  const example=selected==='Duo'&&params.get('example')==='12';
  localLoad(selected,example||params.get('old')==='1').then(()=>{
    if(example){
      smallExample();
      if(params.get('browser')==='1'){
        element('browserTwins').open=true;
        element('browserDuo').open=true;
      }
      element('twins').scrollIntoView();
    }
  });
}
"""


def score_rows(weights, name, sha):
    from arc_weight_study import verify

    path, _ = verify(weights, name, sha)
    data = read(path)
    keys = ["400", "normal", "light"]
    if name == "Duo":
        keys.append("native")
    return {
        str(px): [round(data["groups"]["GJ"][k][str(px)]["pooled"]["f1"], 6) for k in keys]
        for px in data["sizes"]
    }


def score_json(weights, root):
    if not weights:
        return "{}"
    book = {}
    for style in SOURCE:
        path = root / style / "fonts" / f"Bunsen{style}-PanCJK-Compact-VF.otc"
        book[style] = score_rows(weights, style, digest(path))
    book["Duo"] = score_rows(weights, "Duo", DUO["Screen"])
    return json.dumps(book, separators=(",", ":"))


def build(root, old, reference, dest, wasm, serve=False, duo=None, weights=None):
    catalog = {}
    measured = {}
    gj = None
    dest.mkdir(parents=True, exist_ok=True)
    for style in ("Mincho", "Gothic"):
        labels, _, _ = roster(reference / style / "sources.tsv", style)
        require(gj is None or gj == labels, "GJ codes differ")
        gj = labels
        published = old / style / f"Bunsen{style}-PanCJK-VF.otc"
        current = root / style / "fonts" / f"Bunsen{style}-PanCJK-Compact-VF.otc"
        samples = read(root / style / "qa/examples.json")
        require(
            samples["sha256"] == digest(current) and samples["denominator"] == 65534, "different proof data"
        )
        measured[style] = samples["groups"]
        require(digest(published) == SOURCE[style], "wrong comparison font")
        names = [title(style, g) for g in GROUPS]
        for i, name in enumerate(names):
            with TTFont(current, fontNumber=i, lazy=True) as f:
                require(f["name"].getDebugName(1) == name, "wrong face")
        for original, path in [(False, current), (True, published)]:
            record = dict(name=path.name, bytes=path.stat().st_size, style=style, old=original)
            if not original:
                record["faces"] = [s["sha256"] for s in inspect(path)]
            catalog[digest(path)] = record
            if serve:
                link = dest / path.name
                if link.is_symlink():
                    link.unlink()
                link.symlink_to(path.resolve())
    # Additional, optional v0.11.0 reader. Only hashes and the expected
    # sizes go into the public viewer. No Duo outlines are embedded.
    limits = {
        "Compact": (
            72308604,
            [
                "196feee709f0481e6a70d1c6b538fe50442964b1258fbacb397e49fcc9b98862",
                "fd964256a434a9dfea72844e1526baa54e58eb25cfa8b85cbfeb35aec4e52b19",
            ],
        ),
        "Screen": (
            93212728,
            [
                "ea92339f579febcb1040b9c23c1036a2e954f012f0931da5094974dc4face061",
                "a4d2764759156592bedb2b4fa1ac38aa77031bacf8fb70fc771fe252fd0a4bf1",
            ],
        ),
    }
    for variant, sha in DUO.items():
        n, faces = limits[variant]
        name = f"BunsenMincho-Duo-{variant}-VF.otc"
        catalog[sha] = dict(name=name, bytes=n, style="Duo", old=variant == "Screen", faces=faces)
        if duo:
            require(serve, "optional Duo symlinks are for private --serve previews only")
            src = duo / name
            require(
                digest(src) == sha and [s["sha256"] for s in inspect(src)] == faces, "wrong Duo edition"
            )
            link = dest / name
            if link.is_symlink():
                link.unlink()
            link.symlink_to(src.resolve())
    data = sorted((int(k[2:]), ord(v)) for k, v in gj.items())
    template = (LAB / "arc_proof.html").read_text(encoding="utf8")
    script = (LAB / "arc_overlay.js").read_text(encoding="utf8")
    template = template.replace(
        "__OVERLAY__", script.replace("__WASM__", b64encode(wasm.read_bytes()).decode("ascii"))
    )
    html = (
        template.replace("__CATALOG__", json.dumps(catalog, separators=(",", ":")))
        .replace("__MEASURED__", json.dumps(measured, separators=(",", ":")))
        .replace("__GUIDE__", score_json(weights, root))
        .replace("__GJ__", json.dumps(data, separators=(",", ":")))
        .replace("__LOCAL__", LOCAL.replace("__ENABLE_DUO__", "true" if duo else "false") if serve else "")
    )
    if serve:
        copyfile(root / "Mincho/qa/specimen.png", dest / "specimen.png")
    (dest / ("index.html" if serve else "specimen.html")).write_text(html, encoding="utf8")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for key in ("root", "old", "reference", "dest", "wasm"):
        p.add_argument(key, type=Path)
    p.add_argument("--serve", action="store_true", help="Prepare a private preview for a loopback server")
    p.add_argument("--duo", type=Path, help="Optional Duo OTC directory for private --serve only")
    p.add_argument("--weights", type=Path, help="Add the three arc_weight_study.py GJ comparisons")
    build(**vars(p.parse_args()))
