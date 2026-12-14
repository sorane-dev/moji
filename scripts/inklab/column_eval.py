"""Non-overlapping examples with unseen adjacent letter pairs.

Measure the complete generated column. Use a second reader trained on
normalized original cells because width and height are jointly variable.
"""

import argparse
import json
from pathlib import Path

import numpy as np

from archive import ROOT
from columns import open_split
from paper_tone import signals
from column_bank import load, PITCH
from column_plan import platform
from score_column_plan import trials
from score_kuzu import make, bridge_one
from kuzu import load_scribe
from modes import Bank
from recognize import make_reader, recognize
from metrics import interval
from column_ink import Scroll
from column_mix import STRATEGIES
from stitch_net import METHODS as EDGES
from column_clarity import CHOICES, RELEASE

PROJECTION = {"projected": 0.22, "strong": 0.54, "locked": 1.0}


def cohort(root, split, n, limit=0, seed=1183056):
    data = load(root, split)
    val = load(root, "val") if split == "test" else None
    idx = trials(data, n, val)
    marked = np.zeros(len(data["y"]), bool)
    texts = set()
    take = []
    rng = np.random.default_rng(seed + n)
    for k in rng.permutation(idx):
        if marked[k : k + n].any():
            continue
        word = tuple(data["y"][k : k + n])
        if word in texts:
            continue
        texts.add(word)
        marked[k : k + n] = True
        take.append(k)
        if limit and len(take) >= limit:
            break
    pos = np.asarray(take)[:, None] + np.arange(n)
    assert data["novel"][pos[:, :-1]].any(1).all()
    assert (data["id"][pos, 0] == data["id"][pos[:, 0], 0, None]).all()
    return pos, data["y"][pos], data["id"][pos], data["b"][take]


def hints(avg, y, tags):
    n, k = y.shape
    return avg[y, tags[:, :, 1]].reshape(n, 16 * k, 16)


def initial(root, device):
    old, cfg = load_scribe(root / "joining", device)
    single, c = load_scribe(root / "modes", device)
    assert cfg["classes"] == c["classes"]
    bank = Bank(root / "modes")
    with np.load(root / "column-bank/bank.npz") as z:
        avg = z["avg"]
    return old, single, bank, avg, platform(root, device)


def samples(a, n, folder, base, scroll=None):
    u = folder / f"{n}-input.npz"
    pos, y, ids, b = cohort(a.root, a.split, n, a.limit)
    seed = a.seed + 70000 * n
    seeds = np.arange(len(pos)) + seed
    old, single, bank, avg, composer = base
    books = np.zeros(len(y), np.int64)
    tags = np.concatenate(
        [
            composer.choose(y[p], books[p], seeds[p])
            for p in np.array_split(np.arange(len(pos)), 1 + len(pos) // 56)
        ]
    )
    print(
        n,
        "sequences",
        len(y),
        "pages",
        len(np.unique(ids[:, 0, 0])),
        "books",
        len(np.unique(b)),
        flush=True,
    )
    if u.exists():
        with np.load(u) as z:
            if not np.array_equal(z["pos"], pos) or not np.array_equal(z["tags"], tags):
                raise ValueError("stale sample cohort or planner")
    else:
        np.savez(u, pos=pos, y=y, id=ids, b=b, tags=tags, seed=seeds)
    for mode in a.methods:
        batch = max(2, a.batch // n)
        name = f"{n}-{mode}"
        if mode == "solo":
            q = y.reshape(-1, 1)
            chart = np.stack([bank.lookup(int(row[0]), seed + i)[0] for i, row in enumerate(q)])
            ink = make(
                single, folder, name, q, a.guide, seed, a.steps, a.batch, a.reuse, charts=chart
            )
            assert ink.shape == (len(y) * n, 64, 64)
        elif mode == "transfer":
            make(
                old,
                folder,
                name,
                y,
                a.guide,
                seed,
                a.steps,
                batch,
                a.reuse,
                charts=hints(avg, y, tags),
            )
        else:
            if scroll is None:
                raise ValueError("trained column model required")
            style = tags.copy()
            variant = mode.split("_", 1)[0]
            control = (
                mode.split("_", 1)[1]
                if (
                    variant in STRATEGIES
                    or variant in PROJECTION
                    or variant in EDGES
                    or variant in CHOICES
                )
                and "_" in mode
                else mode
            )
            window = RELEASE.get(control) if variant == "lucid" else None
            if window is not None:
                control = variant
            from column_clarity import WINDOW

            if variant in WINDOW:
                window = WINDOW[variant]
            preference, temp, fade = scroll.prefer(variant)
            if preference is not None:
                style = np.concatenate(
                    [
                        composer.choose(y[p], books[p], seeds[p], temp=temp, preference=preference)
                        for p in np.array_split(np.arange(len(y)), 1 + len(y) // 56)
                    ]
                )
            if control == "base":
                style = np.concatenate(
                    [
                        composer.choose(y[p], books[p], seeds[p], base=True)
                        for p in np.array_split(np.arange(len(y)), 1 + len(y) // 56)
                    ]
                )
            elif control == "blank":
                style.fill(-1)
            elif control == "unlinked":
                style[:, :-1, 0] = 0
            elif control == "linked":
                style[:, :-1, 0] = 1
            elif control == "no_links":
                style[:, :, 0] = -1
            elif control == "no_meter":
                style[:, :, 2:] = -1
            elif mode != variant and window is not None and control != variant:
                raise ValueError(mode)
            elif (
                window is None
                and control not in PROJECTION
                and mode != "planned"
                and mode not in STRATEGIES
                and mode not in EDGES
                and mode not in CHOICES
            ):
                raise ValueError(mode)
            chart, emb = scroll.hints(y, style)
            net = scroll.net
            if variant in STRATEGIES:
                net, emb = scroll.blend(y, style, emb, variant)
            rate = PROJECTION.get(
                control,
                PROJECTION.get(variant, 0.54 if variant in EDGES or variant in CHOICES else 0.0),
            )
            if fade:
                rate = ("fade", rate, window) if window is not None else ("fade", rate)
            if variant in EDGES:
                chart, rate = scroll.stitch(y, style, chart, seeds, variant, rate)
            make(
                net,
                folder,
                name,
                y,
                a.guide,
                seed,
                a.steps,
                batch,
                a.reuse,
                charts=chart,
                embedding=emb,
                consistency=rate,
            )
            np.save(folder / (name + "-tags.npy"), style)


def optical_variables(ink, pitch, n):
    # Integrate area and a variation-based perimeter under the same vertical
    # stretch used for printing. Width is 2*area/perimeter in em units.
    tile = ink.reshape(-1, n, 64, 64).astype("float32") / 255
    black = tile.sum((2, 3))
    dx = abs(np.diff(tile, axis=3, prepend=0.0, append=0.0)).sum((2, 3))
    dy = abs(np.diff(tile, axis=2, prepend=0.0, append=0.0)).sum((2, 3))
    width = 2 * black * pitch / np.maximum(1, dx * pitch + dy) / 64
    coverage = black / (64 * 64)
    center = (tile.sum(2) @ np.arange(64) + 0.5 * black) / np.maximum(black, 0.1) / 64.0
    return dict(
        black=coverage.mean(1),
        ink_jump=abs(np.diff(coverage, axis=1)).mean(1),
        width=width.mean(1),
        width_jump=abs(np.diff(width, axis=1)).mean(1),
        center_jump=abs(np.diff(center, axis=1)).mean(1),
        pitch=pitch.mean(1),
        pitch_jump=abs(np.diff(np.log(pitch), axis=1)).mean(1),
        pitch_spread=pitch.std(1),
    )


def describe(pages, v):
    _, idx = np.unique(pages, return_inverse=True)
    vals = np.asarray(v, float)
    avg = np.bincount(idx.ravel(), weights=vals) / np.bincount(idx.ravel())
    return dict(mean=float(vals.mean()), per_page=float(avg.mean()), ci_pages=interval(avg))


def recognize_line(reader, x, y):
    logits, _ = recognize(reader, x.reshape(-1, 64, 64), batch=64)
    return (logits.argmax(1) + 1).reshape(y.shape)


def boundary(x, n):
    out = np.empty((len(x), n - 1, 3), bool)
    for i, r in enumerate(x):
        for j in range(1, n):
            out[i, j - 1] = [
                bridge_one(r, 64 * j, span, t) for span, t in [(9, 128), (12, 128), (9, 96)]
            ]
    return out


def evaluate(a, folder):
    reader, meta = make_reader(a.root / "column-reader", a.device)
    original, cfg = make_reader(a.root / "kuzu-reader", a.device)
    data = open_split(a.root, a.split)
    assert (
        meta["classes"] == cfg["classes"]
        and meta["key"] == json.loads((a.root / "columns/config.json").read_text())["key"]
    )
    out = dict(split=a.split, guide=a.guide, steps=a.steps, seed=a.seed, metrics={})
    for n in a.lengths:
        with np.load(folder / f"{n}-input.npz") as z:
            cache = dict(z)
        pos, y, tags = cache["pos"], cache["y"], cache["tags"]
        pg = cache["id"][:, 0, 0]
        assert np.array_equal(y, data["y"][pos])
        stats = {}
        all_metrics = {}
        for name in ["real", *a.methods]:
            if name == "real":
                x = data["x"][pos].reshape(-1, 64 * n, 64)
                pitch = data["metrics"][pos, 2] / 64.0
                tokens = None
            else:
                with np.load(folder / f"{n}-{name}.npz") as z:
                    assert np.array_equal(y, z["y"].reshape(-1, n))
                    assert float(z["guide"]) == a.guide and int(z["steps"]) == a.steps
                    x = z["ink"].reshape(-1, 64 * n, 64)
                if name in ("solo", "transfer"):
                    tokens = None
                else:
                    tokens = np.load(folder / f"{n}-{name}-tags.npy")
                if name in ("solo", "blank") or name.endswith("no_meter"):
                    pitch = np.ones(y.shape)
                elif name == "transfer":
                    pitch = np.exp(PITCH[tags[:, :, 2]])
                else:
                    pitch = np.exp(PITCH[tokens[:, :, 2]])
            top = recognize_line(reader, x, y)
            other = recognize_line(original, x, y)
            ok = top == y
            hit = boundary(x, n)
            bridge = hit[:, :, 0]
            full = ok.all(1)
            r = optical_variables(x, pitch, n)
            r.update(signals(x))
            r.update(
                tiles=ok.mean(1),
                inner=ok[:, 1:-1].mean(1),
                edge=ok[:, [0, -1]].mean(1),
                full=full,
                old_reader=(other == y).mean(1),
                old_full=(other == y).all(1),
                bridge=bridge.mean(1),
                hard=hit[:, :, 1].mean(1),
                soft=hit[:, :, 2].mean(1),
                joint=full & bridge.any(1),
                connected=bridge.all(1),
            )
            if tokens is not None and (tokens[:, :-1, 0] >= 0).all():
                r["agreement"] = (bridge == tokens[:, :-1, 0]).mean(1)
            for k, v in dict(top=top, other=other, hit=hit, pitch=pitch).items():
                cache[name + "_" + k] = v
            stats[name] = {k: describe(pg, v) for k, v in r.items()}
            all_metrics[name] = r
            print(
                n,
                name,
                *(
                    round(stats[name][m]["mean"], 4)
                    for m in [
                        "tiles",
                        "full",
                        "inner",
                        "old_reader",
                        "bridge",
                        "joint",
                        "black",
                        "pitch",
                        "ink_jump",
                    ]
                ),
                flush=True,
            )
        deltas = {}

        def compare(u, v):
            if u not in all_metrics or v not in all_metrics:
                return
            one = all_metrics[u]
            two = all_metrics[v]
            deltas[u + "_minus_" + v] = {
                k: describe(pg, np.asarray(one[k], float) - np.asarray(two[k], float))
                for k in one
                if k in two
            }

        for other in ["real", "solo", "transfer", "blank", "base", "no_meter", "no_links"]:
            compare("planned", other)
        compare("linked", "unlinked")
        for method in [*STRATEGIES, *PROJECTION, *EDGES, *CHOICES]:
            compare(method + "_linked", method + "_unlinked")
            for sub in ["base", "no_meter", "no_links"]:
                compare(method, method + "_" + sub)
        for trial in [
            *PROJECTION,
            *STRATEGIES,
            *EDGES,
            *CHOICES,
            *("narrow_" + k for k in PROJECTION),
        ]:
            compare(trial, "planned")
            compare(trial, "solo")
            if trial != "projected":
                compare(trial, "projected")
            if trial in EDGES or trial in CHOICES:
                compare(trial, "strong")
            if trial in CHOICES:
                compare(trial, "faint")
        for method in ("calm",):
            for baseline in ("real", "lucid", "distinct"):
                compare(method, baseline)
        for mode in RELEASE:
            compare("lucid_" + mode, "lucid")
            compare("lucid_" + mode, "strong")
        if "planned" in all_metrics and "base" in all_metrics:
            # Compare distributions of diagnostic features, not matches to a
            # particular held-out scribe. No image is aligned here.
            from scipy.stats import wasserstein_distance

            features = [
                "black",
                "width",
                "ink_jump",
                "width_jump",
                "center_jump",
                "pitch",
                "pitch_jump",
                "pitch_spread",
                "halftone",
                "haze",
                "specks",
                "solid",
                "stroke",
            ]
            wd = {
                m: {k: float(wasserstein_distance(all_metrics["real"][k], r[k])) for k in features}
                for m, r in all_metrics.items()
            }
        else:
            wd = {}
        books = {}
        for b in np.unique(cache["b"]):
            sel = cache["b"] == b
            name = json.loads((a.root / "columns/config.json").read_text())["books"][int(b) - 1]
            books[name] = dict(
                n=int(sel.sum()),
                metrics={
                    key: {
                        k: float(np.mean(r[k][sel]))
                        for k in ["bridge", "tiles", "full", "black", "pitch"]
                    }
                    for key, r in all_metrics.items()
                },
            )
        out["metrics"][n] = dict(
            n=len(y),
            pages=len(np.unique(pg)),
            book=books,
            methods=stats,
            differences=deltas,
            wasserstein=wd,
        )
        np.savez_compressed(folder / f"{n}-audit.npz", **cache)
    (folder / "summary.json").write_text(json.dumps(out, indent=1) + "\n")


def cli():
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--out", type=Path)
    p.add_argument("--split", choices=["val", "test"], default="test")
    p.add_argument(
        "--methods",
        nargs="+",
        default=["solo", "transfer", "blank", "base", "planned", "linked", "unlinked"],
    )
    p.add_argument("--lengths", nargs="+", type=int, choices=[3, 4, 6, 8], default=[4, 8])
    p.add_argument("--steps", type=int, default=20)
    p.add_argument(
        "--batch",
        type=int,
        default=64,
        help="batch in tiles, rounded down to a whole number of rows",
    )
    p.add_argument("--seed", type=int, default=188108)
    p.add_argument("--guide", type=float, default=1.55)
    p.add_argument("--limit", type=int, default=0)
    p.add_argument("--reuse", action="store_true")
    p.add_argument("--measure", action="store_true")
    p.add_argument("--device", choices=["cpu", "cuda"], default="cpu")
    a = p.parse_args()
    folder = a.out or a.root / ("column-" + a.split)
    if a.limit and not a.out:
        p.error("use --out for a partial run")
    folder.mkdir(parents=True, exist_ok=True)
    if a.measure:
        evaluate(a, folder)
        return
    base = initial(a.root, a.device)
    scroll = Scroll(a.root, a.device) if set(a.methods) - {"solo", "transfer"} else None
    for n in a.lengths:
        samples(a, n, folder, base, scroll)


if __name__ == "__main__":
    cli()
