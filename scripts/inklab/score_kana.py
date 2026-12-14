"""Evaluate codepoint-only kana synthesis on type families absent from training.

There are no query outlines in the input. The 'oracle' diagnostic explicitly
bypasses the estimator and passes 26 query measurements. It is kept separate
from the reference selection study. Measure the actual reprinted TTF as well.
"""

import argparse
import json
from pathlib import Path

import numpy as np
from PIL import Image
import torch

from blocks import load_weights
from fontout import proof_font
from identity import Retrieval
from kana_data import PANEL, QUERY, REF, KREF, OFFER, index, read, positions, properties
from kana_controls import revise
from kana_flow import Printer
from kana_rules import groups, TypeRules
from kana_reader import load as load_kana_reader, spelling
from mask_vector import curves, glyph
from metrics import compare, interval
from print_data import Face
from score_rules import measures
from sources import ROOT, hash_of
from style_rank import Reader, unit, features

DEFAULT = ["mean", "one", "four", "sixteen", "kana", "kanji", "both", "full", "repeat", "oracle"]
PRIOR = dict(weak=0.20, medium=0.48, firm=0.85, anchor=1.32, meanfield=0.48)
CHANGES = dict(
    weight=(0, 0.22), horizontal=(1, 0.023), vertical=(2, 0.023), size=(3, 0.08), stress=(7, 0.062)
)


def panel(orders):
    order = orders["all"]
    return dict(
        mean="",
        one=order[:1],
        four=order[:4],
        sixteen=order[:16],
        kana=KREF,
        kanji=REF,
        both=REF + KREF,
        full=OFFER,
        repeat=order[:4],
        oracle=None,
        **{key: order[:4] for key in CHANGES},
    )


def plans(printer, root, split, kind):
    x = read(root)
    selected = positions(split)
    letters = panel(printer.orders)["four" if kind in PRIOR else kind]
    if kind == "oracle":
        # Diagnostic only. This is the only branch permitted to touch
        # the query at synthesis; use measured properties, never raster input.
        return np.stack([properties(x[i, index(QUERY)]) for i in selected])
    assert not set(letters) & set(QUERY)
    result = []
    for i in selected:
        data = x[i, index(letters)] if letters else None
        plan, _ = printer.plan(QUERY, data, letters)
        if kind in CHANGES:
            plan = revise(printer.rules, QUERY, plan, **{kind: 1.0})
        result.append(plan)
    return np.stack(result)


def produce(a, split, out):
    printer = Printer(a.root, a.device)
    support = panel(printer.orders)
    cfg = dict(
        model=printer.source,
        styles=PANEL[split],
        query=QUERY,
        guide=a.guide,
        seed=a.seed,
        steps=a.steps,
        letters=support,
    )
    file = out / "config.json"
    if file.exists() and json.loads(file.read_text()) != cfg:
        raise ValueError("kana output settings changed, select a new --out")
    file.write_text(json.dumps(cfg, indent=1, ensure_ascii=False) + "\n")
    for name in a.methods:
        fields = plans(printer, a.root, split, name)
        for i, (face, plan) in enumerate(zip(PANEL[split], fields, strict=True)):
            directory = out / "draft" / name
            directory.mkdir(parents=True, exist_ok=True)
            path = directory / (str(i) + ".npz")
            seed = a.seed + (802165 if name == "repeat" else 0)
            # Same noise per character across all cuts and interventions.
            seeds = np.arange(len(QUERY)) + seed
            if name in PRIOR:
                prior_key = hash_of(a.root / "kana/prior.npz") + str(PRIOR[name])
            else:
                prior_key = ""
            if a.reuse and path.exists():
                with np.load(path) as z:
                    if not np.allclose(z["plan"], plan):
                        raise ValueError("plans differ")
                    if name in PRIOR and z["prior"].item() != prior_key:
                        raise ValueError("prior changed")
                continue
            if name == "mean" and i > 0:
                # A single unconditional specimen per letter, shared by the
                # entire group. HIP reductions need not be bit identical.
                with np.load(directory / "0.npz") as z:
                    assert np.array_equal(z["seeds"], seeds) and np.array_equal(z["plan"], plan)
                    ink = z["ink"]
            else:
                ink = printer.generate(
                    QUERY,
                    plan,
                    seeds,
                    a.steps,
                    a.guide,
                    a.batch,
                    PRIOR.get(name, 0.0),
                    name == "meanfield",
                )
            tmp = path.with_suffix(".writing")
            with tmp.open("wb") as f:
                np.savez_compressed(f, ink=ink, plan=plan, seeds=seeds, prior=prior_key)
            tmp.replace(path)
            print(split, name, i, face, round(float(ink.mean() / 255), 4), flush=True)


def load_case(out, name, n):
    images = []
    plans = []
    for i in range(n):
        with np.load(out / "draft" / name / (str(i) + ".npz")) as z:
            plans.append(z["plan"])
            images.append(z["ink"])
    return np.stack(images), np.stack(plans)


def best_reference(net, x, targets, observed):
    # An exact, strong copy baseline. Choose a *single* training face using
    # the observed letters, and then use its other kana without deformation.
    z = index(observed)
    location = np.asarray([properties(x[i, z]) for i in positions("train")])
    test = np.asarray([properties(x[i, z]) for i in targets])
    d = np.abs(test[:, None, :, :10] - location[None, :, :, :10]) / net.scale[None, None, z, :10]
    ids = positions("train")[d.mean((2, 3)).argmin(1)]
    return np.stack([x[i, index(QUERY)] for i in ids]), ids


def trained_proximity(img, train):
    # Compare only matching codepoints in the training panel; no alignment.
    a = img >= 128
    b = train >= 128
    area = b.sum((-1, -2))
    cand = []
    for r in a:
        inter = np.logical_and(r, b).sum((-1, -2))
        cand.append((inter / (area + r.sum((-1, -2)) - inter).clip(1)).max(0))
    return np.stack(cand)


def render(out, images, keep=True):
    paths = out / "fonts"
    paths.mkdir(exist_ok=True)
    rasters = []
    for j, series in enumerate(images):
        outlines = {ord(c): glyph(curves(v)) for c, v in zip(QUERY, series, strict=True)}
        label = "Ink Lab Kana " + str(j + 1).zfill(2)
        dest = paths / ("InkLabKana-" + str(j + 1).zfill(2) + ".ttf")
        dest.write_bytes(proof_font(outlines, label))
        face = Face(dest)
        rasters.append(np.stack([face.draw(c) for c in QUERY]))
        if not keep:
            dest.unlink()
    return np.stack(rasters)


def load_press(root, faces):
    src = root / "press-mixed-test"
    result = []
    for name in faces:
        entry = json.loads((src / (name + ".json")).read_text())
        with np.load(src / (name + ".npz")) as z:
            result.append(z["mixed"][[entry["chars"].index(c) for c in QUERY]])
    return np.stack(result)


@torch.inference_mode()
def score(a, split, out):
    n = len(PANEL[split])
    ids = positions(split)
    query = index(QUERY)
    data = read(a.root)
    table = json.loads((out / "config.json").read_text())
    net = TypeRules.load(a.root)
    reader = Retrieval(a.root)
    kana_reader = load_kana_reader(a.root)
    judge = load_weights(Reader(), a.root / "style-rank/model.safetensors", "cpu").to(
        memory_format=torch.channels_last
    )
    public = OFFER[16:]
    # Independent recognizer for style. Its prototypes use different characters
    # from the same test fonts. They never enter a loss or the placement model.
    proto = unit(np.stack([features(judge, data[i, index(public)]).mean(0) for i in ids]))
    faces = PANEL[split]
    pack = groups(faces)

    def summary(v):
        u = np.array([float(v[cols].mean()) for cols in pack])
        return dict(mean=float(u.mean()), ci=interval(u))

    target = np.stack([data[i, query] for i in ids])
    train = np.stack([data[i, query] for i in positions("train")])
    truth = properties(target)
    copy4, chosen = best_reference(net, data, ids, table["letters"]["four"])
    images = dict(real=target, nearest4=copy4)
    details = {}
    for key in a.methods:
        images[key], details[key] = load_case(out, key, n)
    if "four" in images:
        images["printed4"] = render(out, images["four"])
    if split == "test" and not a.no_press:
        images["source32"] = load_press(a.root, faces)
    report = dict(
        prior={k: v for k, v in PRIOR.items() if k in images},
        faces=faces,
        families=len(pack),
        params=table,
        copies=[PANEL["train"][j] for j in chosen],
        metrics={},
        contrasts={},
        controls={},
    )
    if a.elastic:
        path = a.root / ("elastic-" + split)
        cache = json.loads((path / "summary.json").read_text())
        if (
            cache["query"] != QUERY
            or cache["refs"] != table["letters"]["four"]
            or cache["targets"] != faces
        ):
            raise ValueError("incompatible cubic job")
        if cache["carriers"] != report["copies"]:
            raise ValueError("different training donor")
        report["elastic"] = cache
        with np.load(path / "prints.npz") as z:
            for tag in cache["methods"]:
                images["vector_" + tag] = z[tag]
    if a.atlas:
        folder = a.root / ("atlas-" + split)
        info = json.loads((folder / "summary.json").read_text())
        if (
            info["query"] != QUERY
            or info["refs"] != table["letters"]["four"]
            or info["targets"] != faces
        ):
            raise ValueError("incompatible shape-space job")
        report["atlas"] = info
        with np.load(folder / "prints.npz") as z:
            for tag in info["methods"]:
                images["atlas_" + tag] = z[tag]
    all_scores = {}
    props = {}
    archive = {}
    for name, ink in images.items():
        stats = properties(ink)
        props[name] = stats
        shape = compare(ink.reshape(-1, 128, 128), target.reshape(-1, 128, 128))
        kinds = reader.ranks(ink.reshape(-1, 128, 128), QUERY * n)
        labels = np.array([reader.char(k) for k in kinds["label"]]).reshape(n, -1)
        rank = labels == np.array(list(QUERY))[None, :]
        kana = spelling(kana_reader, ink.reshape(-1, 128, 128)).reshape(n, -1)
        recognized = kana == np.array(list(QUERY))[None, :]
        finder = features(judge, ink.reshape(-1, 128, 128)).reshape(n, len(QUERY), -1)
        similarity = finder @ proto.T
        guess = similarity.argmax(-1)
        style = guess == np.arange(n)[:, None]
        top = similarity.mean(1).argmax(1) == np.arange(n)
        match = similarity[np.arange(n), :, np.arange(n)]
        near = trained_proximity(ink, train)
        raw = measures(stats, truth, net.scale[query])
        p = {k: v.reshape(n, -1).mean(1) for k, v in shape.items()}
        p.update(
            raw,
            identity=rank.mean(1),
            kana92=recognized.mean(1),
            cut=style.mean(1),
            cut_all=top,
            similarity=match.mean(1),
            train_iou=near.mean(1),
            duplicates=(near == 1.0).mean(1),
        )
        all_scores[name] = p
        report["metrics"][name] = {k: summary(v) for k, v in p.items()}
        archive.update(
            {
                name: ink,
                name + "_measures": stats,
                name + "_letter": labels,
                name + "_reading": kana,
                name + "_cut": guess,
                name + "_near": near,
            }
        )
        for k in ("iou", "area_pp", "combined"):
            archive[name + "_" + k] = shape[k].reshape(n, -1)
        print(
            split,
            name,
            *(
                k + "=" + str(round(report["metrics"][name][k]["mean"], 4))
                for k in (
                    "mae",
                    "ink_pp",
                    "iou",
                    "kana92",
                    "identity",
                    "cut",
                    "similarity",
                    "combined",
                    "train_iou",
                    "duplicates",
                )
            ),
            flush=True,
        )
    pairs = [
        ("atlas_" + k, ref)
        for k in ("profile", "gentle", "elastic", "finish", "vote")
        for ref in ("four", "printed4", "weak", "vector_stable", "nearest4", "source32")
    ]
    pairs += [
        ("atlas_" + x, "atlas_" + y)
        for x, y in [
            ("vote", "common"),
            ("shape", "vote"),
            ("profile", "vote"),
            ("gentle", "shape"),
            ("gentle", "elastic"),
            ("elastic", "vote"),
            ("finish", "profile"),
            ("finish", "unconditioned"),
        ]
    ]
    for k0, k1 in (
        pairs
        + [(k, "four") for k in PRIOR]
        + [
            ("medium", "meanfield"),
            ("four", "kanji"),
            ("one", "mean"),
            ("four", "mean"),
            ("four", "one"),
            ("four", "nearest4"),
            ("sixteen", "four"),
            ("full", "four"),
            ("both", "kanji"),
            ("four", "oracle"),
            ("printed4", "four"),
            ("printed4", "source32"),
            ("both", "source32"),
            ("repeat", "four"),
            ("vector_base", "nearest4"),
            ("vector_guard", "nearest4"),
            ("vector_guard", "vector_base"),
            ("vector_guard", "printed4"),
            ("vector_guard", "vector_nib"),
            ("vector_guard", "source32"),
            ("vector_nib", "vector_pose"),
            ("vector_safe", "vector_local"),
            ("vector_guard", "vector_safe"),
            ("vector_stable", "vector_guard"),
            ("vector_stable", "vector_base"),
            ("vector_stable", "nearest4"),
            ("vector_stable", "printed4"),
            ("vector_stable", "source32"),
            ("vector_stable", "vector_nib"),
        ]
    ):
        if k0 not in images or k1 not in images:
            continue
        report["contrasts"][k0 + "_minus_" + k1] = {
            k: summary(np.asarray(all_scores[k0][k], float) - all_scores[k1][k])
            for k in all_scores[k0]
        }
    if "four" in props:
        z = props["four"]
        if "repeat" in props:
            x, y = [images[k] >= 128 for k in ("four", "repeat")]
            value = (x & y).sum((-1, -2)) / (x | y).sum((-1, -2)).clip(1)
            report["repeat"] = dict(
                iou=summary(value),
                ink_change_pp=summary(
                    np.abs(np.exp(z[:, :, 0]) - np.exp(props["repeat"][:, :, 0])) * 100
                ),
            )
        for name, (index0, goal) in CHANGES.items():
            if name not in props:
                continue
            diff = (props[name] - z)[:, :, index0]
            report["controls"][name] = dict(
                target=goal, achieved=summary(diff), right_direction=summary(diff > 0)
            )
    if "vector_guard" in props:
        for name, (index0, goal) in CHANGES.items():
            tag = "vector_" + name
            if tag not in props:
                continue
            diff = (props[tag] - props["vector_guard"])[:, :, index0]
            report["controls"][tag] = dict(
                target=goal, achieved=summary(diff), right_direction=summary(diff > 0)
            )
    report["per_face"] = {
        f: {m: {k: float(v[i]) for k, v in row.items()} for m, row in all_scores.items()}
        for i, f in enumerate(faces)
    }
    np.savez_compressed(out / "audit.npz", **archive)
    (out / "summary.json").write_text(json.dumps(report, indent=1, ensure_ascii=False) + "\n")
    keys = [
        k
        for k in [
            "mean",
            "kanji",
            "one",
            "four",
            "repeat",
            "printed4",
            "nearest4",
            "vector_guard",
            "vector_stable",
            "atlas_profile",
            "atlas_gentle",
            "source32",
            "oracle",
            "real",
        ]
        if k in images
    ]
    for i, face in enumerate(faces):
        arr = np.vstack([np.hstack(images[k][i, ::4]) for k in keys])
        Image.fromarray(255 - arr).save(out / (str(i) + ".png"))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", type=Path, default=ROOT)
    ap.add_argument("--out", type=Path)
    ap.add_argument(
        "--split",
        choices=["val", "test", "final", "extra"],
        nargs="+",
        default=["test", "extra", "final"],
    )
    ap.add_argument("--device", choices=["cpu", "cuda"], default="cpu")
    ap.add_argument("--batch", type=int, default=20)
    ap.add_argument("--seed", type=int, default=541082)
    ap.add_argument("--steps", type=int, default=18)
    ap.add_argument("--guide", type=float, default=1.24)
    ap.add_argument(
        "--methods", nargs="+", choices=DEFAULT + list(CHANGES) + list(PRIOR), default=DEFAULT
    )
    ap.add_argument("--reuse", action="store_true")
    ap.add_argument("--measure", action="store_true")
    ap.add_argument("--atlas", action="store_true")
    ap.add_argument("--elastic", action="store_true")
    ap.add_argument("--no-press", action="store_true")
    a = ap.parse_args()
    if a.out and len(a.split) > 1:
        ap.error("use --out with a single partition")
    for split in a.split:
        out = a.out or a.root / ("kana-press-" + split)
        out.mkdir(exist_ok=True, parents=True)
        (score if a.measure else produce)(a, split, out)
