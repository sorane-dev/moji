"""Try local ink additions in an isolated CFF font, preserving original paths.

Use synthetic removals for ground truth. Keep a separate, explicitly
unverified observation arm. All contour decisions are made from the input
and out-of-fold predicted coverage, before consulting the original tile.
"""

import argparse
import io
import tempfile
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from time import monotonic

import freetype as ft
import numpy as np
from comparison import read
from fault_audit import reference
from fontTools.pens.areaPen import AreaPen
from fontTools.pens.recordingPen import RecordingPen, replayRecording
from fontTools.pens.reverseContourPen import ReverseContourPen
from fontTools.pens.t2CharStringPen import T2CharStringPen
from fontTools.pens.transformPen import TransformPen
from fontTools.ttLib import TTFont
from infill_study import ARMS, absolute, context, summarize
from metrics import save_json
from omission_data import remove
from outline import compile_otf, set_origin, trace
from polish import likeness
from prepare import digest, render
from quality import SIZES, metrics

UP = 4
CUTS = (0.38, 0.50, 0.62)
FIRST = 0xF0000
PIXEL = 128


def read_paths(font, i):
    name = font.getBestCmap()[FIRST + i]
    top = font["CFF "].cff.topDictIndex[0]
    char = top.CharStrings[name]
    pen = RecordingPen()
    char.draw(pen)
    area = AreaPen(None)
    replayRecording(pen.value, area)
    return name, pen.value, area.value


def append(font, i, layer, j):
    """Preserve each original segment. Only the local overlay may reverse."""
    if font["head"].unitsPerEm != 1000 or layer["head"].unitsPerEm != 1000:
        raise ValueError("unexpected font grid")
    name, org, area = read_paths(font, i)
    _, patch, mass = read_paths(layer, j)
    if not mass or not area:
        return False
    top = font["CFF "].cff.topDictIndex[0]
    char = top.CharStrings[name]
    advance, _ = font["hmtx"][name]
    # Replaying the original through the T2 optimizer can coalesce segments.
    # Keep the entire program (including hints) up to its endchar. Type 2
    # moveto is relative to the previous explicit point after closePath.
    char.decompile()
    if not char.program or char.program[-1] != "endchar":
        raise ValueError("expected a complete CFF1 base program")
    x, y = next(args[-1] for _, args in reversed(org) if args)
    pen = T2CharStringPen(None, None, roundTolerance=0)
    offset = TransformPen(pen, (1, 0, 0, 1, -x, -y))
    replayRecording(patch, offset if area * mass > 0 else ReverseContourPen(offset))
    merged = pen.getCharString(
        private=char.private, globalSubrs=char.globalSubrs, optimize=False
    )
    merged.program = char.program[:-1] + merged.program
    bbox = merged.calcBounds(None)
    if not bbox:
        raise ValueError("lost all strokes")
    top.CharStrings[name] = merged
    font["hmtx"][name] = (advance, round(bbox[0]))
    return True


def validate(before, after, mask):
    """Check every unedited bytecode and every edited path prefix after saving."""
    f, g = (TTFont(io.BytesIO(x)) for x in (before, after))
    cm = f.getBestCmap()
    if cm != g.getBestCmap() or len(mask) != len(cm):
        raise ValueError("reassigned glyphs")
    a, b = (x["CFF "].cff.topDictIndex[0].CharStrings for x in (f, g))
    for i, edit in enumerate(mask):
        name = cm[FIRST + i]
        if not edit:
            if (
                a[name].bytecode != b[name].bytecode
                or f["hmtx"][name] != g["hmtx"][name]
            ):
                raise ValueError(f"edited held-back glyph {i}")
        else:
            initial, updated = a[name].bytecode, b[name].bytecode
            if not initial.endswith(b"\x0e") or not updated.startswith(initial[:-1]):
                raise ValueError(f"re-encoded original CFF commands {i}")
            _, source, _ = read_paths(f, i)
            _, out, _ = read_paths(g, i)
            if out[: len(source)] != source or f["hmtx"][name][0] != g["hmtx"][name][0]:
                raise ValueError(f"changed original geometry {i}")


def opacity(before, estimate):
    """Alpha of the local addition assuming independent subpixel coverage."""
    if (
        before.shape != estimate.shape
        or before.ndim != 2
        or before.dtype != np.uint8
        or estimate.dtype != np.uint8
        or (estimate < before).any()
    ):
        raise ValueError("invalid added ink")
    a = before.astype(np.float32)
    scale = np.maximum(255.0 - a, 32.0)
    return np.rint(255.0 * (estimate - a) / scale).clip(0, 255).astype(np.uint8)


def strokes(pair):
    x, y = pair
    a = opacity(x, y)
    return tuple(
        trace(a, UP, ("-k", str(c))) if a.max() >= c * 255 else "" for c in CUTS
    )


def font_bytes(font):
    buffer = io.BytesIO()
    font.recalcTimestamp = False
    font.save(buffer)
    return buffer.getvalue()


def paint(data, indices, sizes=SIZES):
    face = ft.Face(io.BytesIO(data))
    result = {}
    outside = {}
    gids = [face.get_char_index(FIRST + int(i)) for i in indices]
    if not all(gids) or len(set(gids)) != len(indices):
        raise ValueError("unexpected cmap")
    for s in sizes:
        set_origin(face, s)
        clipped = []
        result[s] = np.stack([render(face, g, s, clipped) for g in gids])
        marked = set(clipped)
        outside[s] = np.asarray([g in marked for g in gids], bool)
    return result, outside


def apply(base, paths, folder):
    files = {i: path for i, path in paths.items() if path}
    edits = []
    if not files:
        return base, edits
    p = folder / "overlay.otf"
    if p.exists():
        p.unlink()
    # Empty rounded paths are screened when read back, before any edits.
    compile_otf(
        {"paths": list(files.values()), "side": PIXEL * UP},
        (),
        font_args=["--no-simplify"],
        font_output=p,
    )
    layer = TTFont(p)
    font = TTFont(io.BytesIO(base))
    for j, i in enumerate(files):
        if append(font, i, layer, j):
            edits.append(i)
    layer.close()
    return font_bytes(font), edits


def correct(base, source, pred, enabled, workers):
    if (
        source.shape != pred.shape
        or enabled.shape != (len(source),)
        or enabled.dtype != bool
    ):
        raise ValueError("unaligned repair")
    use = np.flatnonzero(enabled & (absolute(source, pred) > 0))
    best = absolute(source, pred)
    trials = np.full(len(source), -1, np.int16)
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        with ProcessPoolExecutor(max_workers=workers) as pool:
            paths = dict(
                zip(
                    use,
                    pool.map(
                        strokes, ((source[i], pred[i]) for i in use), chunksize=10
                    ),
                    strict=True,
                )
            )
        for k in range(len(CUTS)):
            data, edited = apply(base, {i: p[k] for i, p in paths.items()}, folder)
            if not edited:
                continue
            ids = np.asarray(edited)
            tiles, over = paint(data, ids, (PIXEL,))
            out = tiles[PIXEL]
            cost = absolute(out, pred[ids])
            # The mask is additive. Penalize any loss caused by rasterization.
            removed = np.maximum(source[ids].astype(np.int16) - out, 0).sum((1, 2))
            cost += removed * 2
            accept = (cost < best[ids]) & ~over[PIXEL]
            best[ids[accept]] = cost[accept]
            trials[ids[accept]] = k
        chosen = {i: p[trials[i]] for i, p in paths.items() if trials[i] >= 0}
        final, edits = apply(base, chosen, folder)
    if set(edits) != set(chosen):
        raise ValueError("lost a patch")
    validate(base, final, trials >= 0)
    return final, trials


def source_font(root, rows, doc, arm):
    cat, deps = reference(root)
    programs = [cat[r["id"]]["kage"] for r in rows]
    if arm != "current":
        ids = (
            read(root / "fault/omissions/dataset.json")["stroke"]
            if arm == "omitted"
            else doc["indices"][0]
        )
        programs = [
            remove(k, i) if i is not None and i >= 0 else k
            for k, i in zip(programs, ids, strict=True)
        ]
    with tempfile.TemporaryDirectory() as tmp:
        p = Path(tmp) / "candidate.otf"
        masks, _, over = compile_otf(
            {"glyphs": programs, "weight": 400, "dependencies": deps},
            SIZES,
            font_output=p,
        )
        return p.read_bytes(), masks, over


def summarize_size(target, before, after, keep, active, outside):
    if not keep.any():
        raise ValueError("empty evaluation group")
    result = summarize(target, before, after, keep, active.astype(float))
    ids = np.flatnonzero(keep)
    a = likeness(target[ids], before[ids])
    b = likeness(target[ids], after[ids])
    delta = before[ids].astype(np.int16) - after[ids]
    residual = target[ids].astype(np.int16) - before[ids]
    missing = np.maximum(residual, 0).sum((1, 2))
    excess = np.maximum(-residual, 0).sum((1, 2))
    total = int(missing.sum() + excess.sum())
    if result["initial"] != total:
        raise ValueError("inconsistent error decomposition")
    result.update(
        initial_iou=float(a.mean()),
        iou=float(b.mean()),
        removed=int(np.maximum(0, delta).sum()),
        clipped=int((keep & outside).sum()),
        missing=int(missing.sum()),
        excess=int(excess.sum()),
        excess_px=int((excess > 255).sum()),
        additive_limit=float(missing.sum() / total) if total else None,
        gated_limit=float(missing[active[ids]].sum() / total) if total else None,
    )
    return result


def compare(target, before, after, keep, enabled, outside):
    rows = {}
    ok = np.ones((2, len(keep)), bool)
    for s in SIZES:
        q = summarize_size(target[s], before[s], after[s], keep, enabled, outside[s])
        lost = np.zeros_like(ok)
        for i in np.flatnonzero(keep):
            for j, x in enumerate((before[s], after[s])):
                m = metrics(target[s][i], x[i])
                ok[j, i] &= not m["changed"]
                lost[j, i] = m["lost"]
        q["lost"] = [int(y.sum()) for y in lost]
        rows[str(s)] = q
    return {
        "sizes": rows,
        "before": int((ok[0] & keep).sum()),
        "after": int((ok[1] & keep).sum()),
        "added": int((~ok[0] & ok[1] & keep).sum()),
        "lost": int((ok[0] & ~ok[1] & keep).sum()),
    }


def proposals(root, source, rows):
    folder = root / source
    report = read(folder / "report.json")
    p = folder / "scores.npz"
    if (
        report["scores"] != digest(p)
        or report["order"] != [x["id"] for x in rows]
        or report["data"] != digest(root / "omission/data.json")
        or report["challenge"] != digest(root / "fault/omissions/dataset.json")
        or report["arms"] != list(ARMS)
    ):
        raise ValueError("stale audit")
    with np.load(p, allow_pickle=False) as archive:
        margins = archive[report["primary"]]
    proposed = {}
    for a in ARMS:
        path = folder / f"proposal-{a}.raw"
        if digest(path) != report["predictions"][a]:
            raise ValueError("stale proposal")
        proposed[a] = np.memmap(path, np.uint8, "r", shape=(len(rows), PIXEL, PIXEL))
    return proposed, dict(zip(ARMS, margins, strict=True)), report


def verify(root, name, workers):
    start = monotonic()
    rows, inputs, keep, doc = context(root)
    proposed, margins, info = proposals(root, name, rows)
    folder = root / name / "outline"
    folder.mkdir(exist_ok=True)
    result = {}
    for arm in ARMS:
        base, before, over = source_font(root, rows, doc, arm)
        source = folder / f"{arm}-base.otf"
        source.write_bytes(base)
        if arm == "current":
            reference = before
        if not np.array_equal(before[128], inputs[arm][0]):
            raise ValueError("candidate no longer reproduces input")
        clipped = {i - 1 for sizes in over.values() for i in sizes}
        ok = keep["current"].copy()
        ok[list(clipped)] = False
        if arm == "current":
            usable = ok
        allowed = ok & usable
        payload = {"base": digest(source)}
        for mode in ("alerts", "all"):
            active = allowed & (margins[arm] > 0) if mode == "alerts" else allowed
            raw, chosen = correct(base, before[128], proposed[arm], active, workers)
            p = folder / f"{arm}-{mode}.otf"
            p.write_bytes(raw)
            tiles, overrun = paint(p.read_bytes(), range(len(rows)))
            for s in SIZES:
                if (overrun[s] & allowed).any() or not np.array_equal(
                    tiles[s][chosen < 0], before[s][chosen < 0]
                ):
                    raise ValueError("unrelated coverage changed")
            stats = compare(
                reference, before, tiles, keep[arm] & allowed, active, overrun
            )
            stats.update(
                font=digest(p),
                edited=int((chosen >= 0).sum()),
                choices=chosen.tolist(),
                withheld=np.flatnonzero(~allowed).tolist(),
            )
            payload[mode] = stats
            x = stats["sizes"]["128"]
            print(
                name,
                arm,
                mode,
                stats["edited"],
                x["improved"],
                x["worse"],
                x["gain"],
                stats["before"],
                stats["after"],
                round(monotonic() - start, 1),
                flush=True,
            )
        result[arm] = payload
    save_json(
        folder / "report.json",
        {
            "source": digest(root / name / "report.json"),
            "policy": info["primary"],
            "arms": result,
            "thresholds": list(CUTS),
        },
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("model", choices=("infill", "ink", "hybrid", "refine"))
    p.add_argument("--workers", type=int, default=2)
    a = p.parse_args()
    verify(a.root, a.model, a.workers)
