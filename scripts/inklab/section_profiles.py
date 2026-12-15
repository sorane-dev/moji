"""Package paired support fits for the existing standalone outline kit."""

from argparse import ArgumentParser
from pathlib import Path
from shutil import copyfile
import json

from cut_design import family
from cut_port import KIT, Rule
from cut_profiles import NAMES, load_kit
from elastic_curves import Contours
from ids_tree import Lexis
from print_data import Face
from section_port import Heads
from sources import ROOT, fonts, hash_of

FILES = {
    "width": "stroke-model",
    "frame": "cut-plain",
    "pair": "shore-model",
    "pair-plain": "shore-blind",
}


def load(base):
    folder = base / "sections"
    cfg = json.loads((folder / "profiles.json").read_text())
    if cfg["version"] != 1 or cfg["kit"] != hash_of(base / "catalog.json"):
        raise ValueError("wrong kit")
    for k in FILES:
        if hash_of(folder / (k + ".safetensors")) != cfg["models"][k]:
            raise ValueError("wrong checkpoint " + k)
    return Heads(folder), cfg


def fit(heads, rule, paths, regular, target, src, dst, ids, first=0, second=0):
    images = None
    if not dst.is_dir():
        a, b = Face(src, n=256, index=first), Face(dst, n=256, index=second)
        images = [(a.draw(c), b.draw(c)) for c in rule.letters]
    return heads.calibrate(rule.condition, rule.letters, paths, regular, target, images, ids)


def build(root, base):
    _, kit = load_kit(base)
    ids = Lexis(root / "sources/IDS.TXT")
    folder = base / "sections"
    folder.mkdir(exist_ok=True)
    stamps = {}
    for key, k in FILES.items():
        path = folder / (key + ".safetensors")
        copyfile(root / k / "model.safetensors", path)
        stamps[key] = hash_of(path)
    heads = Heads(folder)
    profiles = {}
    avail = fonts(root)
    for key, (group, i, _) in NAMES.items():
        f = family(group)
        src, dst = avail[f[0]], avail[f[i]]
        row = kit["profiles"][key]
        assert row["source"] == hash_of(src) and row["target"] == hash_of(dst)
        rule = Rule(**row["rules"]["kanji"])
        a, b = Face(src), Face(dst)
        face = Contours(src)
        paths = [face.get(c) for c in rule.letters]
        face.close()
        data = [[v.draw(c) for c in rule.letters] for v in (a, b)]
        entry = fit(heads, rule, paths, *data, src, dst, ids)
        profiles[key] = entry
        print(key, entry["links"], entry["beta"], flush=True)
    doc = dict(
        version=1,
        models=stamps,
        kit=hash_of(base / "catalog.json"),
        ids=hash_of(root / "sources/IDS.TXT"),
        profiles=profiles,
    )
    (folder / "profiles.json").write_text(
        json.dumps(doc, separators=(",", ":"), ensure_ascii=False, allow_nan=False) + "\n"
    )
    load(base)


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--base", type=Path, default=KIT)
    build(**vars(p.parse_args()))
