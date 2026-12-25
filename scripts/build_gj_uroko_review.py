"""Build the static GJ terminal gallery and a fixed, stratified review queue."""

import argparse
import json
import shutil
from collections import Counter
from hashlib import sha256
from pathlib import Path

ASSETS = ("ref", "before", "after", "gothic-before", "gothic-after")
QUEUE = "gj-uroko-80-v1"


def stable_order(row, purpose):
    return sha256(f"{QUEUE}/{purpose}/{row['id']}/{row['stroke']}".encode()).digest()


def sample(rows, size):
    if len(rows) < size:
        raise ValueError(f"need {size} examples in a stratum, found {len(rows)}")
    return sorted(rows, key=lambda row: stable_order(row, "sample"))[:size]


def select_queue(rows, controls):
    starred = []
    for old, new in ((0, 2), (2, 0)):
        direction = f"{old}_to_{new}"
        matching = [row for row in rows if (row["from"], row["to"]) == (old, new)]
        for sign, predicate in (
            ("improved", lambda delta: delta > 0),
            ("not_improved", lambda delta: delta <= 0),
        ):
            group = sorted(
                (row for row in matching if predicate(row["local_delta"])),
                key=lambda row: (abs(row["local_delta"]), row["id"]),
            )
            median = len(group) // 2
            for severity, batch in (
                ("small", group[:median]),
                ("large", group[median:]),
            ):
                label = f"{direction}/{sign}/{severity}"
                starred.extend({**row, "stratum": label} for row in sample(batch, 8))

        matching = [row for row in controls if (row["from"], row["to"]) == (old, new)]
        starred.extend(
            {**row, "stratum": f"{direction}/model_abstained"}
            for row in sample(matching, 8)
        )

    if len(starred) != 80 or len({row["id"] for row in starred}) != 80:
        raise ValueError("expected 80 distinct glyphs")
    return sorted(starred, key=lambda row: stable_order(row, "display"))


def build(rendered, output):
    if rendered.resolve() == output.resolve():
        raise ValueError("the render and published directories must differ")
    data = json.loads((rendered / "review.json").read_text())
    controls = data.pop("controls")
    rows = data["rows"]
    queue = select_queue(rows, controls)
    data["queue_version"] = QUEUE
    data["queue"] = queue
    data["queue_counts"] = dict(Counter(row["stratum"] for row in queue))
    asset_dir = output / "images"
    asset_dir.mkdir(parents=True, exist_ok=True)
    retained_rows = {row["id"]: row for row in (*rows, *queue)}
    for glyph in retained_rows:
        if len(glyph) != 8 or not glyph.startswith("gj") or not glyph[2:].isdigit():
            raise ValueError(f"invalid glyph ID {glyph!r}")
        for image in ASSETS:
            filename = f"{glyph}-{image}.png"
            shutil.copyfile(rendered / "images" / filename, asset_dir / filename)
    manifest = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    (output / "review.json").write_text(manifest)
    template = Path(__file__).with_name("gj_uroko_review.html").read_text()
    page = template.replace("/*REVIEW_DATA*/", manifest.replace("<", "\\u003c"))
    (output / "index.html").write_text(page)
    (output / "queue-80.html").write_text(page)
    (output / "queue-80-equivalent.html").write_text(page)
    (output / "queue-80.json").write_text(manifest)
    print(json.dumps(data["queue_counts"], sort_keys=True))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("rendered", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    build(args.rendered, args.output)


if __name__ == "__main__":
    main()
