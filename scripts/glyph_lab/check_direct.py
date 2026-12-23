"""Check identity and exact raster overlap independently from the training loader."""

import argparse
from collections import Counter
from hashlib import sha256
from pathlib import Path

from comparison import read
from contours import rows_for
from fidelity import Master
from metrics import save_json
from prepare import digest, split


def audit(root):
    train = read(root / "train/manifest.json")["rows"]
    limit = max(read(root / f"proxy{s}.json")["count"] for s in (24, 48))
    qa = read(root / "qa/train/manifest.json")["rows"]
    if train[limit : limit + len(qa)] != qa:
        raise ValueError("classifier samples differ from reserved training suffix")
    total = limit + len(qa)
    extra = root / "qa/refit/manifest.json"
    if extra.exists():
        meta = read(extra)
        if meta["rows"] != train[total:] or meta["offset"] != total:
            raise ValueError("unexpected calibration rows")
        total = len(train)
    groups = {}
    used = {}
    partitions = [
        "train",
        "validation",
        "test",
        "qa/validation",
        "qa/test",
        "qa/confirm",
        "gj",
    ]
    if (root / "raster/manifest.json").exists():
        partitions.append("raster")
    for name in (
        "supplement",
        "novel",
        "other_mj",
        "other_gj",
        "scale_gj",
        "ivs",
        "fresh_gj",
        "fresh_ivs",
        "cal_train",
        "cal_validation",
        "cal_test",
        "cal_gj",
        "view_test",
        "view_gj",
        "integral_ivs",
        "integral_gj",
    ):
        if (root / "qa" / name / "manifest.json").exists():
            partitions.append(f"qa/{name}")
    for name in partitions:
        part = name.split("/")[-1]
        rows, font, signature = rows_for(
            root / "qa" if name.startswith("qa/") else root, part
        )
        if name == "train":
            rows = rows[:total]
        master = Master(font, rows)
        previous = Counter()
        for r, gid in zip(rows, master.gids, strict=True):
            if part not in (
                "gj",
                "other_gj",
                "scale_gj",
                "fresh_gj",
                "cal_gj",
                "view_gj",
                "integral_gj",
            ) and split(r["radical"]) != (
                "test"
                if part
                in (
                    "confirm",
                    "raster",
                    "novel",
                    "other_mj",
                    "ivs",
                    "fresh_ivs",
                    "integral_ivs",
                )
                else "validation"
                if part == "supplement"
                else part.removeprefix("cal_").removeprefix("view_")
            ):
                raise ValueError(f"misplaced glyph {r['id']}")
            if part in ("ivs", "fresh_ivs", "integral_ivs"):
                # A default glyph may have been a prior test, never training.
                cp = r["codepoint"]
                # This final challenge permits a different variation sequence
                # on a previous test base, never an ID or raster alias.
                key = "alternate" if part == "integral_ivs" else "base"
                if (
                    used.get(("codepoint", cp)) in ("train", "qa/cal_train")
                    or (key, cp) in used
                ):
                    raise ValueError("reused IVS base")
                used[key, cp] = name
                if master.face.get_char_index(cp) == gid or r["default"] == r["id"]:
                    raise ValueError("expected non-default variant")
            elif ("base", r.get("codepoint")) in used:
                raise ValueError("previously selected IVS base")
            for k in (
                ("id",)
                if part in ("ivs", "fresh_ivs", "integral_ivs")
                else ("id", "codepoint", "source")
            ):
                if k in r and used.setdefault((k, r[k]), name) != name:
                    raise ValueError(f"{k} present in more than one partition")
            key = (str(font), gid)
            if key in used:
                raise ValueError("reused GID within a font")
            used[key] = name
        for start in range(0, len(rows), 128):
            view = Master(font, rows[start : start + 128])
            for tile in view.images(256):
                key = ("raster", sha256(tile).digest())
                if key in used:
                    previous[used[key]] += 1
                else:
                    used[key] = name
        groups[name] = {
            "rows": len(rows),
            "source": digest(font),
            "manifest": signature,
            "identical": dict(previous),
        }
        print(name, len(rows), "identical masks", dict(previous), flush=True)
    save_json(root / "repair/isolation.json", groups)
    if any("train" in groups[name]["identical"] for name in groups if name != "train"):
        raise ValueError("a held-out raster is present in training")
    if any(
        groups.get(name, {}).get("identical")
        for name in (
            "qa/novel",
            "qa/supplement",
            "qa/other_mj",
            "qa/other_gj",
            "qa/ivs",
            "qa/scale_gj",
            "qa/fresh_gj",
            "qa/fresh_ivs",
            "qa/cal_train",
            "qa/cal_validation",
            "qa/cal_test",
            "qa/cal_gj",
            "qa/view_test",
            "qa/view_gj",
            "qa/integral_ivs",
            "qa/integral_gj",
        )
    ):
        raise ValueError("a new evaluation raster was previously used")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    args = p.parse_args()
    audit(args.root)
