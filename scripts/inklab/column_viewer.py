"""An audit of every held-out transcription, including failed generations."""

import argparse
from pathlib import Path
import json

import numpy as np

from archive import ROOT
from archive_viewer import strip
from columns import open_split
from viewer import write_page


def build(root, limit=0):
    path = root / "column-test"
    summary = json.loads((path / "summary.json").read_text())
    plan = json.loads((root / "column-plan/assessment.json").read_text())["test"]
    pages = json.loads((root / "crops/books.json").read_text())["pages"]
    characters = json.loads((root / "columns/config.json").read_text())["classes"]
    lookup = np.array([""] + [chr(k) for k in characters])
    data = open_split(root, "test")
    output = []
    keys = [
        "real",
        "solo",
        "base",
        "planned",
        "narrow",
        "linked",
        "unlinked",
        "narrow_linked",
        "narrow_unlinked",
        "blank",
        "no_links",
        "no_meter",
        "projected",
        "strong",
        "strong_linked",
        "strong_unlinked",
        "transfer",
        "faint",
        "common",
        "clear",
        "soft",
        "distinct",
        "lucid",
        "lucid_linked",
        "lucid_unlinked",
        "calm",
        "calm_linked",
        "calm_unlinked",
    ]
    stats = path / "variety.json"
    variety = json.loads(stats.read_text()) if stats.exists() else {}
    sizes = [int(key) for key in summary["metrics"]]
    fields = [
        key
        for key in keys
        if all(key in summary["metrics"][str(size)]["methods"] for size in sizes)
    ]
    for n in sizes:
        with np.load(path / f"{n}-audit.npz") as z:
            sample = dict(z)
        pos = sample["pos"]
        assert np.array_equal(data["y"][pos], sample["y"])
        assert np.array_equal(data["id"][pos], sample["id"])
        choices = {}
        for key in fields:
            if key not in ("real", "solo", "transfer", "blank"):
                choice = np.load(path / f"{n}-{key}-tags.npy")
                assert choice.shape == sample["tags"].shape
                if np.any(choice != sample["tags"]):
                    choices[key] = choice
        names = lookup[sample["y"]]
        unseen = data["novel"][pos[:, :-1]]
        assert unseen.any(1).all()
        images = {"real": data["x"][pos].reshape(-1, 64 * n, 64)}
        for key in fields[1:]:
            with np.load(path / f"{n}-{key}.npz") as z:
                assert np.array_equal(z["y"].reshape(-1, n), sample["y"])
                images[key] = z["ink"].reshape(-1, 64 * n, 64)
        for i in range(min(len(pos), limit or len(pos))):
            ids = sample["id"][i]
            page = pages[ids[0, 0]]
            note = {}
            for k in fields:
                note[k] = ["".join(lookup[sample[k + suffix][i]]) for suffix in ("_top", "_other")]
                note[k].append("".join("1" if t else "0" for t in sample[k + "_hit"][i, :, 0]))
                note[k].append(np.rint(1000 * sample[k + "_pitch"][i]).astype("int32").tolist())
            v = dict(
                text="".join(names[i]),
                seams=np.flatnonzero(unseen[i]).tolist(),
                seed=int(sample["seed"][i]),
                book=page["book"],
                page=page["id"],
                indices=ids[:, 1].tolist(),
                decision=sample["tags"][i].tolist(),
                settings={k: tags[i].tolist() for k, tags in choices.items()},
                chart=strip([images[k][i] for k in fields]),
                values=note,
            )
            output.append(v)
        print(n, len(output), fields, flush=True)
    write_page(
        root,
        "columns",
        dict(
            summary=summary, plan=plan, keys=fields, rows=output, variety=variety, small=bool(limit)
        ),
        "columns-preview" if limit else None,
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--limit", type=int, default=0)
    build(**vars(p.parse_args()))
