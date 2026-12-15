"""What survives spelling control in a continuous ink field?

Unknown-to-training pair sequences are reused across methods. The target
spelling is an input in one task and hidden in another. Report unrestricted
and within-reading matches separately. Aggregate differences by source page.
"""

from argparse import ArgumentParser
from pathlib import Path
from time import monotonic
import json
import numpy as np

from column_eval import boundary, optical_variables
from columns import open_split
from jibo_data import read
from linked_ink import CHOICES
from linked_data import load, candidates
from linked_proofs import TREATMENTS, artifact, folder, verified
from paper_tone import signals
from recognize import make_reader, recognize
from sources import ROOT, hash_of


class Observe:
    def __init__(self, root, device):
        self.coarse, book = make_reader(root / "column-reader", device)
        self.fine, base = make_reader(root / "linked-reader", device)
        self.isolated, cfg = make_reader(root / "jibo-reader", device)
        self.cfg = read(root / "linked-bank/config.json")
        assert book["classes"] == self.cfg["classes"]
        assert base["classes"] == cfg["classes"] == self.cfg["forms"]
        assert base["key"] == hash_of(root / "spelling/train.npz")
        self.lookup, self.names = candidates(self.cfg)
        self.stamps = {
            k: hash_of(root / k / "model.safetensors")
            for k in ("column-reader", "linked-reader", "jibo-reader")
        }
        self.count = np.r_[
            0, np.load(root / "linked-bank/bank.npz")["count"][self.cfg["pad"] + 1 :].sum(1)
        ]

    def evaluate(self, ink, y):
        x = ink.reshape(-1, 64, 64)

        def identify(model):
            return recognize(model, x, batch=64)[0]

        basic = identify(self.coarse)
        fine = identify(self.fine)
        other = identify(self.isolated)

        def decide(z):
            return (z.argmax(1) + 1).reshape(y.shape)

        known = self.lookup[y.ravel(), 1:]
        return dict(
            read=decide(basic),
            form=decide(fine),
            given=decide(np.where(known, fine, -np.inf)),
            isolated=decide(other),
            joins=boundary(ink, y.shape[1]).astype(np.uint8),
        )


def summarise(values):
    out = {}
    for name, pair in values.items():
        value, weight = pair
        n = float(weight.sum())
        if n:
            out[name] = dict(mean=float(value.sum() / n), n=round(n))
    return out


def contrasts(values, base, pg, book, draws=3000):
    common = [
        k
        for k in values
        if k in base and np.array_equal(values[k][1], base[k][1]) and base[k][1].sum() > 0
    ]
    if not common:
        return {}
    change = np.stack([values[k][0].astype(float) - base[k][0] for k in common], axis=1)
    size = np.stack([base[k][1] for k in common], axis=1)
    rng = np.random.default_rng(4837316)
    numer = np.zeros((draws, len(common)))
    denom = np.zeros_like(numer)
    for v in np.unique(book):
        ix = book == v
        _, block = np.unique(pg[ix], return_inverse=True)
        n = int(block.max()) + 1
        delta = np.zeros((n, len(common)))
        count = np.zeros_like(delta)
        np.add.at(delta, block, change[ix])
        np.add.at(count, block, size[ix])
        # Resample pages within each source. Correlations between
        # neighbouring letters in one row do not multiply the sample size.
        frequency = rng.multinomial(n, np.ones(n) / n, size=draws).astype(float)
        numer += frequency @ delta
        denom += frequency @ count
    out = {}
    for j, k in enumerate(common):
        valid = denom[:, j] > 0
        scores = numer[valid, j] / denom[valid, j]
        out[k] = dict(
            mean=float(change[:, j].sum() / size[:, j].sum()),
            interval=np.quantile(scores, [0.025, 0.975]).tolist(),
            reps=int(valid.sum()),
        )
    return out


def details(eye, d, raw, obs, kind, original=None):
    y = d["y"]
    n, m = y.shape
    text = d["v"]
    requested = raw.get("requested", text)
    moved = kind == "changed"
    predicted = kind in ("predicted", "frequent")
    rows = d["away"] if predicted else (d["move"] >= 0 if moved else np.ones(n, bool))
    truth = requested if moved else text
    eligible = d["multi"]
    assert not np.any((text <= 0) & eligible)
    fine = obs["form"]
    read = obs["read"] == y
    valid = fine == truth
    actual = obs["joins"][:, :, 0].astype(bool)
    out = {}

    def add(name, val, mask=None):
        value = np.asarray(val, np.float64).reshape(n, -1)
        if mask is not None:
            mask = np.asarray(mask).reshape(n, -1)
            assert value.shape == mask.shape, name
            out[name] = ((value * mask).sum(1) * rows, mask.sum(1) * rows)
        else:
            out[name] = (value.sum(1) * rows, rows.astype(np.int64) * value.shape[1])

    add("letter", read)
    add("reading", read.all(1))
    add("full", (read & (~eligible | valid)).all(1))
    add("form", valid, eligible)
    add("conditional", obs["given"] == truth, eligible)
    add("old_reader", obs["isolated"] == truth, eligible)
    add("both", valid & read, eligible)
    add("sparse", valid, eligible & (eye.count[truth] < 100))
    add("known", valid, truth > 0)
    add("interior", valid[:, 1:-1], eligible[:, 1:-1])
    add("correct_request", fine == requested, eligible)
    if predicted:
        add("choice", truth == requested, eligible)
        add("pipeline", (truth == requested) & (requested == fine) & read, eligible)
    add("bridge", actual)
    add("bridge_wide", obs["joins"][:, :, 1])
    add("touch", actual.any(1))
    if kind != "real":
        intent = raw["tags"][:, :-1, 0]
        add("intended", intent)
        add("agreement", actual == intent)
        add("open", ~actual, intent == 0)
        add("connected", actual, intent == 1)
        add("pairs", actual == d["links"][:, :, 0])
    stats = optical_variables(raw["ink"], raw["pitch"], m)
    stats.update(signals(raw["ink"]))
    for k in ["haze", "halftone", "specks", "pitch", "black", "width", "pitch_jump"]:
        add(k, stats[k])
    if moved:
        src, obs0 = original
        assert np.array_equal(src["pitch"], raw["pitch"])
        move = d["move"]
        pos = move[:, None] == np.arange(m)
        assert np.array_equal(pos, truth != text)
        for idx, name in ((0, "primary"), (1, "nearby")):
            test = np.abs(np.arange(m) - move[:, None]) == idx
            if idx == 0:
                add("changed", fine != obs0["form"], test)
                add("first_ok", obs0["form"] == text, test)
                add("second_ok", fine == truth, test)
                add("two_ok", (obs0["form"] == text) & valid, test)
                add("two_read", (obs0["read"] == y) & read, test)
                add("two_given", (obs0["given"] == text) & (obs["given"] == truth), test)
            else:
                add("reading_preserved", obs0["read"] == obs["read"], test)
                add("reading_lost", ~read, test & (obs0["read"] == y))
                add("spelling_lost", ~valid, test & eligible & (obs0["form"] == text))
        delta = (
            np.abs(raw["ink"].astype(float) - src["ink"]).reshape(n, m, 64, 64).mean((2, 3)) / 255.0
        )
        offset = abs(np.arange(m) - move[:, None])
        add("changed_area", delta, offset == 0)
        add("nearest_area", delta, offset == 1)
        add("rest_area", delta, offset >= 2)
        seam = (np.arange(m - 1) == move[:, None]) | (np.arange(m - 1) + 1 == move[:, None])
        add("neighbor_join", actual == obs0["joins"][:, :, 0], seam)
        add("other_join", actual == obs0["joins"][:, :, 0], ~seam)
    return out


def show(name, items):
    keys = [
        "reading",
        "form",
        "both",
        "full",
        "bridge",
        "agreement",
        "haze",
        "choice",
        "pipeline",
        "two_ok",
        "reading_lost",
        "spelling_lost",
    ]
    print(name, " ".join(f"{k} {items[k]['mean']:.4f}" for k in keys if k in items), flush=True)


def read_trial(path, meta, y, ink, eye, reuse):
    stamp = dict(file=meta, judges=eye.stamps)
    mark = path.with_suffix(".json")
    if reuse and path.exists() and mark.exists():
        saved = read(mark)
        if saved == stamp | dict(result=hash_of(path)):
            with np.load(path) as z:
                return dict(z)
    ans = eye.evaluate(ink, y)
    np.savez_compressed(path, **ans)
    mark.write_text(json.dumps(stamp | dict(result=hash_of(path)), indent=1) + "\n")
    return ans


def score(a):
    t = monotonic()
    eye = Observe(a.root, a.device)
    out = a.out or folder(a.root, a.split)
    overall = dict(split=a.split, judges=eye.stamps, records={})
    src = open_split(a.root, a.split)
    names = read(a.root / "column-bank/config.json")["books"]
    if "changed" in a.conditions and (
        "specified" not in a.conditions
        or a.conditions.index("specified") > a.conditions.index("changed")
    ):
        raise ValueError("score specified before changed")
    assert set(a.baselines) <= set(a.methods)
    for n in a.lengths:
        panel, db = load(a.root, a.split, n, answers=True)
        if db["bank"] != eye.cfg["bank"]:
            raise ValueError("inconsistent layouts")
        allkeys = np.arange(len(panel["y"]))
        if a.cut:
            allkeys = allkeys[: a.cut]
        d = {k: v[allkeys] for k, v in panel.items()}
        pos = d["pos"]
        assert np.array_equal(src["y"][pos], d["y"])
        pg = d["id"][:, 0, 0]
        raw = dict(ink=src["x"][pos].reshape(-1, n * 64, 64), pitch=src["metrics"][pos, 2] / 64.0)
        meta = overall["records"][n] = dict(
            data=db,
            files={},
            n=len(pg),
            pages=len(np.unique(pg)),
            sources=[names[k - 1] for k in np.unique(d["book"])],
            results={},
            differences={},
        )
        stamp = dict(
            digest=db["answer"],
            n=len(pg),
            pixels=hash_of(a.root / f"columns/{a.split}.npz")
            if (a.root / f"columns/{a.split}.npz").is_file()
            else db["query"],
        )
        obs = read_trial(out / f"{n}-real-observe.npz", stamp, d["y"], raw["ink"], eye, a.reuse)
        assert np.array_equal(obs["joins"], d["links"]), "seam detector disagrees"
        reality = details(eye, d, raw, obs, "real")
        meta["results"]["real"] = summarise(reality)
        show(f"{n} real", meta["results"]["real"])
        prior = {"specified": {"real": reality}}
        for method in a.methods:
            first = None
            for kind in a.conditions:
                f = artifact(out, n, kind, method)
                block, record = verified(f, db["query"])
                if not np.array_equal(block["keys"], allkeys):
                    raise ValueError(f"cohort mismatch {f.name}")
                assert np.array_equal(block["requested"], d[TREATMENTS[kind]])
                if kind == "changed":
                    assert record["recipe"]["pair"] == meta["files"]["specified-" + method]["hash"]
                key = kind + "-" + method
                meta["files"][key] = record
                obs = read_trial(
                    out / f"{n}-{key}-observe.npz",
                    record["hash"],
                    d["y"],
                    block["ink"],
                    eye,
                    a.reuse,
                )
                stat = details(eye, d, block, obs, kind, first)
                if kind == "specified":
                    first = block, obs
                row = meta["results"][key] = summarise(stat)
                row["sources"] = {
                    names[k - 1]: summarise(
                        {
                            name: (array[d["book"] == k], count[d["book"] == k])
                            for name, (array, count) in stat.items()
                        }
                    )
                    for k in np.unique(d["book"])
                }
                show(f"{n} {key}", row)
                references = prior.setdefault(kind, {})
                if kind == "frequent" and method in prior.get("predicted", {}):
                    reference = prior["predicted"][method]
                    meta["differences"]["predicted-" + method + "-frequent"] = contrasts(
                        reference, stat, pg, d["book"]
                    )
                for old, ref in references.items():
                    if old == "real":
                        continue
                    meta["differences"][key + "-" + old] = contrasts(stat, ref, pg, d["book"])
                if method in a.baselines or kind == "predicted":
                    references[method] = stat
        print(n, "time", round(monotonic() - t, 1), flush=True)
    (out / (a.name + ".json")).write_text(json.dumps(overall, indent=1, allow_nan=False) + "\n")


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--split", choices=["val", "test"], default="val")
    p.add_argument("--device", choices=["cpu", "cuda"], default="cpu")
    p.add_argument("--out", type=Path)
    p.add_argument("--name", default="summary")
    p.add_argument("--lengths", nargs="+", type=int, choices=[4, 8], default=[4, 8])
    p.add_argument(
        "--methods", nargs="+", choices=list(CHOICES), default=["calm", "prefer", "charts", "clear"]
    )
    p.add_argument("--baselines", nargs="*", default=["calm", "charts"])
    p.add_argument(
        "--conditions", nargs="+", choices=list(TREATMENTS), default=["specified", "changed"]
    )
    p.add_argument("--cut", type=int, default=0)
    p.add_argument("--reuse", action="store_true")
    a = p.parse_args()
    if a.cut and not a.out:
        p.error("use --out for a partial run")
    score(a)
