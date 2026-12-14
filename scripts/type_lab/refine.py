"""Propose small, reviewable changes for ambiguous glyphs. Never modify the fonts."""

import argparse
import json
import math
import subprocess
from io import BytesIO
from pathlib import Path

import torch
from audit import FACES
from fontTools.ttLib import TTFont
from prepare import EXE, LAB, digest
from reader import SIZES, Reader, render
from safetensors.torch import load_file


def variations():
    # Every proposal can be recreated with controls available in the browser.
    yield {}
    for seed in range(1, 13):
        yield {"seed": seed}
    for seed in (0, 1, 2, 3):
        for k, values in [
            ("aperture", [-0.30, 0.30]),
            ("size", [0.98, 1.02]),
            ("horizontal", [0.94]),
            ("vertical", [0.94]),
        ]:
            for v in values:
                yield {"seed": seed, k: v}


def proof(directory, c):
    return json.loads((directory / f"u{ord(c):04X}.json").read_text())


def distance(a, b):
    """Reject a new contact warning, clipping, or a changed topology count."""
    if a["topology"] != b["topology"] or b["plan"]["fit"] < a["plan"]["fit"] - 0.0001:
        return None
    if not all(pair in a["contact_risks"] for pair in b["contact_risks"]):
        return None
    x, y = a["measured"], b["measured"]
    changes = [
        abs(x["ink"] - y["ink"]),
        math.dist(x["center"], y["center"]),
        max(abs(i - j) for i, j in zip(x["span"], y["span"], strict=True)),
    ]
    normalized = [v / limit for v, limit in zip(changes, (1.8, 4, 6), strict=True)]
    if max(normalized) > 1:
        return None
    return round(sum(v * v for v in normalized), 6)


def draw(root, style, text, i, ctl):
    folder = root / "refine" / style / str(i)
    folder.mkdir(parents=True, exist_ok=True)
    controls = folder / "controls.json"
    controls.write_text(json.dumps(ctl))
    subprocess.run(
        [
            EXE,
            "draw",
            "--text",
            text,
            "--dict",
            root / "dictionary.json",
            "--out",
            folder,
            "--face",
            FACES[style],
            "--controls",
            controls,
        ],
        check=True,
        stdout=subprocess.DEVNULL,
    )
    return folder


def insert(font, folder, chars):
    # FreeType's auto-hinter can change the raster of an identical outline
    # when using a tiny subset. Preserve the full repertoire for all variants.
    cmap = font.getBestCmap()
    with TTFont(folder / "proof.ttf", lazy=True) as subset:
        for c in chars:
            dst, src = cmap[ord(c)], subset.getBestCmap()[ord(c)]
            font["glyf"][dst] = subset["glyf"][src]
            font["hmtx"][dst] = subset["hmtx"][src]


def snapshot(font):
    data = BytesIO()
    font.save(data)
    return data.getvalue()


@torch.inference_mode()
def propose(root):
    path = root / "fonts" / "audit.json"
    audit = json.loads(path.read_text())
    reader = root / "reader" / "reader.safetensors"
    if digest(reader) != audit["reader"]:
        raise ValueError("reader has changed since audit")
    classes = (root / "common.txt").read_text()
    net = Reader(len(classes))
    net.load_state_dict(load_file(reader))
    net.eval()
    options = list(variations())
    report = {
        "audit": digest(path),
        "sizes": SIZES,
        "options": options,
        "suggestions": {},
        "unresolved": {},
    }
    for style, face in FACES.items():
        raw = root / "fonts" / f"MojiDraft-{style}.ttf"
        info = audit["fonts"][style]
        if digest(raw) != info["sha256"] or face != info["face"]:
            raise ValueError("font has changed since audit")
        chars = "".join(
            sorted({c for f, c, _, _ in audit["disagreements"] if f == style})
        )
        if not chars:
            continue
        labels = torch.tensor([classes.index(c) for c in chars])
        expected = render(raw, chars, SIZES)
        font = TTFont(raw, recalcBBoxes=False, recalcTimestamp=False, lazy=True)
        successes = {}
        for i, ctl in enumerate(options):
            folder = draw(root, style, chars, i, ctl)
            insert(font, folder, chars)
            pixels = render(BytesIO(snapshot(font)), chars, SIZES)
            if i == 0 and not (pixels == expected).all():
                raise ValueError("initial proof changed since audit")
            logits = net(torch.from_numpy(pixels).flatten(0, 1)).reshape(
                len(SIZES), len(chars), -1
            )
            target = logits[:, torch.arange(len(chars)), labels].clone()
            logits[:, torch.arange(len(chars)), labels] = -torch.inf
            # Scores compare the intended label with its strongest rival.
            margin = target - logits.amax(-1)
            if i == 0:
                initial = {c: proof(folder, c) for c in chars}
                continue
            checksum = digest(folder / "proof.ttf")
            for j, c in enumerate(chars):
                m = margin[:, j].min().item()
                if m <= 0:
                    continue
                d = distance(initial[c], proof(folder, c))
                if d is None:
                    continue
                result = {
                    "index": i,
                    "distance": d,
                    "font_sha256": checksum,
                    "margins": [round(v, 4) for v in margin[:, j].tolist()],
                }
                # Saturating margin bonus favours a small change over chasing
                # the highest score on the very reader used to flag the glyph.
                score = d + 0.5 * math.exp(-m)
                if c not in successes or successes[c][0] > score:
                    successes[c] = score, result
        report["suggestions"][style] = {
            c: successes[c][1] for c in chars if c in successes
        }
        report["unresolved"][style] = [c for c in chars if c not in successes]
        font.close()
        with TTFont(
            raw, recalcBBoxes=False, recalcTimestamp=False, lazy=True
        ) as combined:
            for c, (_, item) in successes.items():
                insert(combined, root / "refine" / style / str(item["index"]), c)
            data = snapshot(combined)
        # Temporary combined proof only. It is not the distributed font.
        (root / "refine" / style / "preview.ttf").write_bytes(data)
        pixels = render(BytesIO(data), chars, SIZES)
        logits = net(torch.from_numpy(pixels).flatten(0, 1)).reshape(
            len(SIZES), len(chars), -1
        )
        for j, c in enumerate(chars):
            if (
                c in successes
                and not (logits[:, j].argmax(1) == labels[j]).all().item()
            ):
                raise ValueError(f"combined font verification failed for {c}")
        report.setdefault("preview", {})[style] = digest(
            root / "refine" / style / "preview.ttf"
        )
        print(
            style,
            len(successes),
            "/",
            len(chars),
            "remaining",
            report["unresolved"][style],
            flush=True,
        )
    (root / "fonts" / "refine.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n"
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=LAB)
    torch.set_num_threads(4)
    propose(p.parse_args().root)
