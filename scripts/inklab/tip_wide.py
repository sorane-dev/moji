"""Independent application: characters outside the original 6,355.

Prepare only source stumps and evaluation inputs. The extra controls,
test font contours and per-letter comparisons are not released.
"""

from argparse import ArgumentParser
from pathlib import Path
import subprocess
import json

from sources import HERE, ROOT, fonts, hash_of
from tip_labels import CHARS, LABELS
from tip_atlas import build
from tip_kage import collect, PIN
from tip_web import OUT


FONTS = [
    ("BIZUDMincho-Regular", False),
    ("BIZUDGothic-Regular", True),
    ("BIZUDMincho-Bold", False),
    ("BIZUDGothic-Bold", True),
    ("ipaexm", False),
    ("ipaexg", True),
    ("NotoSerifCJK-Regular", False),
    ("NotoSansCJK-Regular", True),
    ("ShipporiMincho-Regular", False),
]


def plan(root):
    folder = root / "nibs" / "wide"
    folder.mkdir(parents=True, exist_ok=True)
    letters = sorted(set(CHARS["extra"]))
    assert len(letters) == 3695 and not set(letters) & set(LABELS)
    return folder, letters


def main(o):
    folder, letters = plan(o.root)
    if o.action == "source":
        sha = subprocess.check_output(
            ["git", "-C", str(o.source), "rev-parse", "HEAD"], text=True
        ).strip()
        assert sha == PIN
        labels = {c: 6 for c in letters}
        collect(folder, o.dump, o.source, labels)
        build(folder, o.jobs, labels)
        return
    items = [(k, str(fonts(o.root)[k]), sans, hash_of(fonts(o.root)[k])) for k, sans in FONTS]
    (folder / "inputs.json").write_text(
        json.dumps(dict(letters=letters, fonts=items), ensure_ascii=False)
    )
    tasks = [
        subprocess.Popen(
            [o.node, str(HERE / "tip_wide.mjs"), str(o.page), str(folder), str(j), str(o.jobs)]
        )
        for j in range(o.jobs)
    ]
    exits = [p.wait() for p in tasks]
    if any(exits):
        raise RuntimeError(f"reader status {exits}")


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("action", choices=["source", "targets"])
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--jobs", type=int, default=3)
    p.add_argument("--node", default="node")
    p.add_argument("--page", type=Path, default=OUT)
    p.add_argument(
        "--dump", type=Path, default=Path("work/type-lab/sources/glyphwiki/dump_newest_only.txt")
    )
    p.add_argument("--source", type=Path, default=Path("work/inklab-v6"))
    main(p.parse_args())
