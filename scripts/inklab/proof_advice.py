"""Use IDS and a learned proofing model to rank and mark printed alternatives."""

from functools import lru_cache
import json

import numpy as np

from proof_features import expected, measure
from proof_model import apply, loads, point_map, propose, VERSION, DEFAULT
from sources import hash_of
from type_proposals import plans, print_plans

STRATEGIES = ["cautious", "balanced", "gap", "risk", "fit", "narrow", "pressure", "matched"]


class Advisor:
    def __init__(self, root):
        self.targets = expected(root)
        path = root / "role-proof/model.json"
        self.record = json.loads(path.read_text())
        if self.record["version"] != VERSION or self.record["data"] != self.targets.signature:
            raise ValueError("校正モデルと作字用の辞書が一致しません")
        self.weights = loads(self.record["fit"])
        self.version = hash_of(path)

    def analyze(self, row, k, policy="cautious", choice=None):
        data = measure(row, k, self.targets)
        if data["names"] != self.record["names"] or data["bands"] != self.record["bands"]:
            raise ValueError("校正モデルと特徴量の順序が違います")
        n = len(data["x"])
        pred = apply(data["x"], np.array([n]), self.weights, data["tiles"])
        indices, prices = propose(pred, np.array([n]))
        best = int(indices[policy][0])
        if choice is not None and not 0 <= choice < n:
            raise ValueError("候補の番号が範囲外です")
        pick = best if choice is None else int(choice)
        cases = []
        for j, case in enumerate(row["candidates"]):
            marks = point_map(pred["heat"][j])
            cases.append(
                dict(
                    no=j + 1,
                    method=case["mode"],
                    example="".join(s["letter"] for s in case["sources"]),
                    risk=float(pred["prob"][j]),
                    count=data["observed"][j, 1].astype(int).tolist(),
                    marks=marks,
                    shift=case["shift"],
                    price=float(prices[j] - prices[DEFAULT]),
                )
            )
        advice = dict(
            selected=pick + 1,
            recommended=best + 1,
            policy=policy,
            number=n,
            initial=DEFAULT + 1,
            expected=data["expected"][1].tolist(),
            cases=cases,
            choices={s: int(v[0]) + 1 for s, v in indices.items()},
        )
        return advice, pred["heat"]

    def generate(self, book, formulas, policy="cautious", choices=None):
        rows = plans(book, formulas)
        print_plans(rows)
        for i, row in enumerate(rows):
            rank = None if not choices else choices[i]
            row["advice"], row["maps"] = self.analyze(row, book.k, policy, rank)
        return rows


@lru_cache(maxsize=1)
def cached(root, mod):
    return Advisor(root)


def load(root):
    return cached(root, (root / "role-proof/model.json").stat().st_mtime_ns)
