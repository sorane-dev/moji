"""Rebuild Regular from matched source data. Never reuse gvar after changing a point."""

from __future__ import annotations

import argparse
import json
import tempfile
import zipfile
import zlib
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import cv2
import freetype as ft
import numpy as np
from fontTools import __version__ as fonttools_version
from fontTools.ttLib import TTFont
from fontTools.ttLib.tables._g_l_y_f import Glyph

if __package__:
    from .gothic_bench import inputs, predict
    from .gothic_data import ROOT, digest, save
    from .gothic_diacritics import alphabet
    from .gothic_fit import compile_face, edge, set_metrics
    from .gothic_overlap import clean
    from .gothic_quality import fit_error, render
    from .gothic_regular import fit_record, validate
    from .gothic_sources import Sources, infer_all, prediction_sets
    from .gothic_train import TRANSFER
else:
    from gothic_bench import inputs, predict
    from gothic_data import ROOT, digest, save
    from gothic_diacritics import alphabet
    from gothic_fit import compile_face, edge, set_metrics
    from gothic_overlap import clean
    from gothic_quality import fit_error, render
    from gothic_regular import fit_record, validate
    from gothic_sources import Sources, infer_all, prediction_sets
    from gothic_train import TRANSFER


def fit_key(args):
    root = Path(__file__).resolve().parent
    src = Sources(args.proto)
    files = [src.mj, src.ipa("g"), src.ipa("m"), src.proto / "classification.json"]
    files += [
        root / p
        for p in (
            "gothic_sources.py",
            "gothic_regular.py",
            "gothic_fit.py",
            "gothic_quality.py",
            "gothic_geometry.py",
            "gothic_geometry.cc",
            "../compact_health.h",
        )
    ]
    return {
        "files": {p.name: digest(p) for p in files},
        "fonttools": fonttools_version,
        "freetype": ft.version(),
        "opencv": cv2.__version__,
        "numpy": np.__version__,
    }


def jobs(args, plan):
    version = fit_key(args)
    direct = [
        (args.proto, i, kind, name, None, False)
        for i, (kind, name) in plan.items()
        if kind == "ipa"
    ]
    if direct:
        yield "ipa", json.dumps(version, sort_keys=True), direct
    for chunk, padded, data in prediction_sets(args, plan, infer=False):
        pending = [
            (args.proto, i, *plan[i], mask, padded)
            for i, mask in zip(chunk.gids, data["pred"], strict=True)
            if padded or not edge(cv2.GaussianBlur(mask, (0, 0), 0.75))
        ]
        if pending:
            yield (
                chunk.path.stem,
                json.dumps([version, chunk.key, digest(chunk.path)], sort_keys=True),
                pending,
            )


def save_fits(file, key, gids, results):
    shapes, end, masks, records = [], [0], [], []
    for result in results:
        blob = b"" if result.glyph is None else result.glyph.compile(None)
        shapes.append(blob)
        end.append(end[-1] + len(blob))
        masks.append(
            np.zeros((256, 256), np.uint8) if result.target is None else result.target
        )
        records.append(result.report())
    file.parent.mkdir(exist_ok=True, parents=True)
    with tempfile.TemporaryDirectory(dir=file.parent) as temp:
        tmp = Path(temp) / file.name
        np.savez_compressed(
            tmp,
            key=key,
            gids=gids,
            shapes=np.frombuffer(b"".join(shapes), np.uint8),
            end=end,
            masks=np.stack(masks),
            records=json.dumps(records, allow_nan=False),
        )
        tmp.replace(file)


def load_fits(file, key, gids):
    with np.load(file, allow_pickle=False) as z:
        if z["key"].item() != key or not np.array_equal(gids, z["gids"]):
            raise ValueError(f"Different fitting inputs for {file}")
        end, masks, blob = z["end"], z["masks"], z["shapes"].tobytes()
        logs = json.loads(z["records"].item())
    if (
        len(end) != len(gids) + 1
        or end[0] != 0
        or end[-1] != len(blob)
        or np.any(np.diff(end) < 0)
        or masks.shape != (len(gids), 256, 256)
        or masks.dtype != np.uint8
        or len(logs) != len(gids)
    ):
        raise ValueError(f"Invalid fitted data in {file}")
    return [
        (gid, blob[end[k] : end[k + 1]], masks[k], logs[k])
        for k, gid in enumerate(gids)
    ]


def rescue(args, gids, plan):
    """A different checkpoint can supply a retry. All the same tests still apply."""
    face = ft.Face(str(Sources(args.proto).mj))
    pending = list(gids)
    passed = {}
    for model in args.rescue:
        if not pending:
            break
        src = np.stack([render(face, i) for i in pending])
        pred = predict([model], src, device=args.device, transfer=args.transfer)
        batch = inputs(
            src, pending, pred, face, [model], args.device, args.transfer, 120
        )
        for gid, (_, y, pad, _) in zip(pending, batch, strict=True):
            result = fit_record((args.proto, gid, *plan[gid], y, pad))
            if result.glyph is not None:
                result.params["rescue"] = digest(model)
                passed[gid] = result
        pending = [i for i in pending if i not in passed]
    return passed


def apply_alternates(args, plan, loaded, file, key, building):
    copies = alphabet(args.proto)
    ids = [
        i
        for i, b, _, _ in loaded
        if not b and i not in copies and plan[i][0] == "general"
    ]
    updates = {}
    if ids and args.rescue:
        signature = json.dumps(
            [
                key,
                digest(file),
                digest(Path(__file__)),
                [digest(p) for p in args.rescue],
            ]
        )
        path = args.out / "rescues" / file.name
        if building:
            choices = rescue(args, ids, plan)
            kept = [i for i in ids if i in choices]
            if kept:
                save_fits(path, signature, kept, [choices[i] for i in kept])
            for i in kept:
                r = choices[i]
                updates[i] = (r.glyph.compile(None), r.target, r.report())
        else:
            for i, b, t, r in load_fits(path, signature, ids):
                updates[i] = (b, t, r)
    for i, b, t, r in loaded:
        if i in copies:
            copied = copies[i]
            yield i, copied.glyph.compile(None), copied.target, copied.report()
        elif i in updates:
            blob, mask, log = updates[i]
            yield i, blob, mask, {**log, "primary": r}
        else:
            yield i, b, t, r


def records(args, plan, pool=None):
    seen = set()
    for label, key, batch in jobs(args, plan):
        file = args.out / "fits" / f"{label}.npz"
        gids = [job[1] for job in batch]
        try:
            loaded = load_fits(file, key, gids)
        except (
            KeyError,
            ValueError,
            TypeError,
            EOFError,
            FileNotFoundError,
            zipfile.BadZipFile,
            zlib.error,
        ):
            if pool is None:
                raise
            output = list(pool.map(fit_record, batch, chunksize=8))
            save_fits(file, key, gids, output)
            loaded = load_fits(file, key, gids)
            bad = [i for i, blob, _, _ in loaded if not blob]
            print(
                f"{label}: {len(gids)} fitted, {len(bad)} to review {bad[:20]}",
                flush=True,
            )
        if seen.intersection(gids):
            raise ValueError(f"Duplicate GIDs for {file}")
        seen.update(gids)
        yield from apply_alternates(args, plan, loaded, file, key, pool is not None)
    if seen != set(plan):
        raise ValueError(f"Missing GIDs {sorted(seen ^ set(plan))[:20]}")


def fit_all(args):
    plan = Sources(args.proto).plan()
    summary = Counter()
    review = {}
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        for gid, blob, _, report in records(args, plan, pool):
            summary[report["params"].get("image", "rejected")] += 1
            if not blob:
                review[gid] = report
    save(args.out / "rejected.json", review)
    print(dict(summary), flush=True)
    return bool(review)


def regular(args):
    sources = Sources(args.proto)
    plan = sources.plan()
    if not args.base:
        raise ValueError("Supply a base collection")
    with (
        TTFont(args.base, fontNumber=0, recalcTimestamp=False) as font,
        TTFont(sources.mj) as mj,
    ):
        if (
            font["head"].unitsPerEm != 2048
            or mj.getGlyphOrder() != font.getGlyphOrder()
            or len(font["fvar"].axes) != 1
            or font["fvar"].axes[0].axisTag != "wght"
        ):
            raise ValueError("Expected the variable MJ face with IPAmj's GID order")
        for tag in ("gvar", "fvar", "HVAR", "STAT", "avar"):
            if tag in font:
                del font[tag]
        for gid, blob, _, report in records(args, plan):
            if not report["passed"] or not blob:
                raise ValueError(f"Unresolved candidate {gid}")
            g = Glyph(blob)
            g.expand(None)
            name = font.getGlyphName(gid)
            if (
                font["hmtx"][name][0] != mj["hmtx"][name][0]
                or font["vmtx"][name][0] != mj["vmtx"][name][0]
            ):
                raise ValueError(f"Unexpected advance {gid}")
            font["glyf"][name] = g
            set_metrics(font, name, g, mj)
        changed = clean(font, plan)
        save(args.out / "overlap-report.json", changed)
        with tempfile.TemporaryDirectory(dir=args.out) as tmp:
            dest = Path(tmp) / "Regular.ttf"
            font.save(dest)
            verify_regular(args, dest)
            dest.replace(args.out / "Regular.ttf")


def verify_regular(args, path):
    source = Sources(args.proto)
    plan = source.plan()
    actual, original = [ft.Face(str(p)) for p in (path, source.mj)]
    if actual.has_multiple_masters:
        actual.set_var_design_coords([400])
    report = {}
    for gid, blob, target, record in records(args, plan):
        if not blob:
            raise ValueError(f"Unresolved candidate {gid}")
        got = render(actual, gid)
        kind, name = plan[gid]
        if gid in alphabet(args.proto):
            expected = compile_face([alphabet(args.proto)[gid].glyph])
            if not np.array_equal(
                render(actual, gid, pad=96), render(expected, 1, pad=96)
            ):
                raise ValueError(f"Incorrect alphabetic composition {gid} {name}")
        elif kind == "ipa":
            if not np.array_equal(got, target):
                raise ValueError(f"IPAex mismatch {gid} {name}")
        else:
            error = fit_error(target, got) or validate(render(original, gid), got)
            if error:
                raise ValueError(f"Regular {error} {gid} {name}")
        report[gid] = record
    save(args.out / "regular-report.json", report)
    print(f"{len(report)} verified from {path}", flush=True)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("stage", choices=("infer", "fit", "regular", "verify"))
    p.add_argument("--proto", type=Path, default=ROOT)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument(
        "--base",
        type=Path,
        help="Input VF collection (regular) or candidate to check (verify)",
    )
    p.add_argument("--model", action="append", required=True, type=Path)
    p.add_argument("--kana", type=Path, required=True)
    p.add_argument(
        "--rescue",
        type=Path,
        action="append",
        default=[],
        help="Ordered fallbacks for rejected general glyphs only",
    )
    p.add_argument("--transfer", type=Path, default=TRANSFER)
    p.add_argument("--device", choices=("flex", "wgpu"), default="flex")
    p.add_argument("--workers", type=int, default=4)
    args = p.parse_args()
    if args.workers < 1 or (args.stage in ("regular", "verify") and not args.base):
        p.error("Specify positive --workers and a --base for regular or verify")
    cv2.setNumThreads(1)
    if args.stage == "infer":
        infer_all(args)
    if args.stage == "fit":
        return int(fit_all(args))
    if args.stage == "regular":
        regular(args)
    if args.stage == "verify":
        verify_regular(args, args.base)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
