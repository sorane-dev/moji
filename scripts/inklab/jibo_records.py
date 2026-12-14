"""Freeze split and label inventories for jibo-aware generation."""

import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path

import numpy as np
from archive import records, gather, PAGE, U
from jibo_data import links, read, SPLITS
from sources import ROOT


def digest(idx, labels):
    h = hashlib.sha256(idx.astype("<i8").tobytes())
    h.update(labels.astype("<i8").tobytes())
    return h.hexdigest()


def design(root, min_count=48):
    folder = root / "jibo"
    catalog, z = links(root)
    prior = read(root / "modes/config.json")
    db, _, rows, b, sets = records(root)
    assert db["books"] == prior["books"]
    # Only direct (not devoiced) examples can enter the sound+variant
    # inventory and the generative model. The base label must be in Scribe.
    block = z["valid"] & ~z["marked"] & np.isin(z["sound"], prior["classes"])
    tokens = z["sound"].astype("int64") * 0x110000 + z["variant"]
    splits = {}
    for split in SPLITS:
        sel = sets[split]
        splits[split] = sel[block[sel]]
    keys, cnt = np.unique(tokens[splits["train"]], return_counts=True)
    train = keys[cnt >= min_count]
    lookup = {
        ord(item["sound"]) * 0x110000 + ord(item["char"]): item for item in catalog["variants"]
    }
    classes = []
    for k in train:
        entry = lookup[k]
        s = entry["sound"]
        code = entry["char"]
        classes.append(
            dict(
                sound=s,
                char=code,
                scalar=ord(code),
                base=entry.get("base", ""),
                mj=entry.get("mj", ""),
                label=prior["classes"].index(ord(s)) + 1,
                source=entry["folders"],
            )
        )
    assert len(train) > 0 and len(train) == len(classes)
    stats = {}
    for split, idx in splits.items():
        valid = np.isin(tokens[idx], train)
        i = idx[valid]
        y = np.searchsorted(train, tokens[i])
        assert np.array_equal(rows[i, U], np.array([ord(a["sound"]) for a in classes])[y])
        frequency = np.bincount(y, minlength=len(classes))
        for item, c in zip(classes, frequency, strict=True):
            item[split] = int(c)
        key = digest(i, y)
        stats[split] = dict(
            exact=len(idx),
            used=len(i),
            omitted=len(idx) - len(i),
            types=int((frequency > 0).sum()),
            books=len(set(b[i])),
            hash=key,
        )
        np.savez_compressed(
            folder / (split + ".npz"), idx=i, label=y + 1, b=b[i], page=rows[i, PAGE]
        )
        print(split, stats[split], flush=True)
    repeats = Counter(c["sound"] for c in classes)
    grouped = {}
    for split in ["val", "test"]:
        # Require multiple observed variants of one sound to prevent
        # single-option questions from inflating the evidence.
        eligible = Counter(c["sound"] for c in classes if c[split] >= 12)
        primary = [
            j + 1 for j, c in enumerate(classes) if c[split] >= 12 and eligible[c["sound"]] >= 2
        ]
        grouped[split] = dict(
            common=primary,
            unused_sound=[s for s in repeats if not eligible[s]],
            variants=len(primary),
            sounds=len(set(classes[j - 1]["sound"] for j in primary)),
        )
        print(split, "primary", len(primary), grouped[split]["sounds"], flush=True)
    cfg = dict(
        classes=classes,
        threshold=min_count,
        source=catalog["index"],
        credit=catalog["credit"],
        train_hash=prior["split"],
        splits=stats,
        evaluation=grouped,
        variability=dict(repeats),
    )
    (folder / "groups.json").write_text(json.dumps(cfg, ensure_ascii=False, indent=1) + "\n")
    print(dict(repeats))


def open_set(root, split, images=True):
    base = root / "jibo"
    cfg = read(base / "groups.json")
    with np.load(base / (split + ".npz")) as bundle:
        r = dict(bundle)
    y = r["label"]
    idx = r["idx"]
    key = digest(idx, y - 1)
    assert key == cfg["splits"][split]["hash"]
    data = dict(
        y=y[:, None].astype(np.int64),
        b=r["b"],
        key=key,
        ids=idx,
        page=r["page"],
        sound=np.array([c["label"] for c in cfg["classes"]])[y - 1],
    )
    if images:
        _, shards, _, _, _ = records(root)
        data["x"] = gather(root, False, shards, idx)
    return data, cfg


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--min-count", type=int, default=48)
    design(**vars(p.parse_args()))
