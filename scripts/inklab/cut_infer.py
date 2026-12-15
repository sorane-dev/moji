"""Inference on held-out characters. Target images are restricted to references."""

from dataclasses import dataclass
import numpy as np

from cut_data import file_for, REFERENCE, REVISION
from cut_design import family, subset
from cut_motion import curves, action, BASIC, LEVELS, RETAIN
from cut_samples import choose
from cut_style import examples
from print_data import KANA
from sources import fonts, hash_of


@dataclass
class Panel:
    family: str
    chars: str
    items: list
    script: np.ndarray
    supports: dict
    source: str
    root: object

    def keys(self, reference):
        if reference == "split":
            return [
                ("hira" if ord(c) < 0x30A0 else "kata") if flag else "kanji"
                for c, flag in zip(self.chars, self.script, strict=True)
            ]
        if reference == "match":
            return ["kana" if kind else "kanji" for kind in self.script]
        if reference == "cross":
            return ["kanji" if kind else "kana" for kind in self.script]
        return [reference] * len(self.chars)

    def refs(self, key, reference="match"):
        values = self.supports[key]
        return np.stack([values[k] for k in self.keys(reference)])


def load_panel(root, name, limit=0):
    src = family(name)[0]
    with np.load(file_for(root, name), allow_pickle=False) as z:
        sha = hash_of(fonts(root)[src])
        assert str(z["sha"]) == sha and int(z["version"]) == REVISION
        observed = str(z["chars"])
        assert observed == REFERENCE + subset(root, name)
        ids = choose(observed, limit)
        letters = "".join(observed[j] for j in ids)
        arrays = {k: z[k] for k in ("x", "geo", "adj", "view", "base")}
        pos = np.r_[0, np.cumsum(z["size"])]
        items = [{k: v[pos[i] : pos[i + 1]] for k, v in arrays.items()} for i in ids]
    script = np.array([c in KANA for c in letters])
    assert not set(letters).intersection(REFERENCE)
    return Panel(name, letters, items, script, examples(root, name), sha, root)


def options(panel, model, key, methods, alt=None):
    from cut_calibrate import Adapter, CALIBRATE
    from cut_space import MODES, protect, LEARNED
    from gap_model import restore as gap_model

    adapter = Adapter(panel, model, key)
    predicted = {}

    def estimate(ref, network=model):
        tag = (ref, id(network))
        if tag not in predicted:
            if network is None:
                raise ValueError("missing motion model")
            predicted[tag] = curves(network, panel.items, panel.refs(key, ref), panel.script)
        return predicted[tag]

    def solve(method):
        if method in CALIBRATE:
            return adapter.run(method)
        other = method in ("cross", "four", "kana", "kanji", "split")
        ref = method if other else "match"
        values = panel.refs(key, ref)
        if method in BASIC:
            draft = [None] * len(panel.chars)
            apply = method
        else:
            draft = estimate(ref, alt if method == "blind" else model)
            apply = "safe" if other or method == "blind" else method
        if apply not in (*BASIC, *LEVELS, *RETAIN, "direct", "projection", "projected"):
            raise ValueError(method)
        result = [
            action(item, s, apply, delta)
            for item, s, delta in zip(panel.items, values, draft, strict=True)
        ]
        return result

    saved = {}
    required = {MODES[m][0] for m in methods if m in MODES}
    for method in methods:
        name = MODES[method][0] if method in MODES else method
        if name in required and name not in saved:
            saved[name] = solve(name)
        motions = saved[name] if name in saved else solve(name)
        if method in MODES:
            net = (
                gap_model(
                    panel.root
                    / ("gap-blind" if method in ("meetblind", "airblind") else "gap-model")
                )
                if method in LEARNED
                else None
            )
            motions = [
                protect(it, d, method, net, s, script)
                for it, d, s, script in zip(
                    panel.items, motions, panel.refs(key), panel.script, strict=True
                )
            ]
        yield method, motions
