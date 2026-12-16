#!/usr/bin/env python3
"""Print a reversible KAGE Studio draft from two matching local proof reports.

Reads the generated catalog. Never writes the catalog, public overlay, review
database, or an existing file. The import ID is distinct even after Studio's
canonical_id conversion. Reviewers must check the original source.
"""

import argparse
import base64
import json
import math
from hashlib import sha256
from pathlib import Path

from finish_plan import require

ELIGIBLE = {"needs_review", "ai_draft", "high_confidence", "abstain"}


def digest(text):
    return sha256(text.encode()).hexdigest()


def one(rows):
    data = list(rows)
    require(len(data) == 1, "missing or duplicate draft")
    return data[0]


def dependencies(raw, sources):
    closure = {}
    todo = [raw]
    while todo:
        text = todo.pop()
        for e in text.split("$"):
            parts = e.split(":")
            if int(parts[0]) % 100 != 99:
                continue
            key = parts[7]
            exact = key if key in sources else key.split("@")[0]
            require(exact in sources, f"dependency not bundled: {key}")
            if exact not in closure:
                closure[exact] = sources[exact]
                todo.append(closure[exact])
    return closure


def replay(raw, edit):
    lines = raw.split("$")
    i = edit["entry"]
    require(0 <= i < len(lines) and lines[i] == edit["before"], "entry changed")
    before = lines[i].split(":")
    after = edit["after"].split(":")
    n = {1: 2, 2: 3, 3: 3, 4: 3, 6: 4, 7: 4}.get(int(before[0]) % 100)
    require(
        n and len(after) == len(before) == 3 + n * 2 and edit["point"] in (0, n - 1),
        "expected a primitive endpoint",
    )
    start = 3 + 2 * edit["point"]
    require(
        before[:start] == after[:start] and before[start + 2 :] == after[start + 2 :],
        "other fields changed",
    )
    xy = list(map(float, before[start : start + 2]))
    fresh = list(map(float, after[start : start + 2]))
    neighbor = start + 2 if start == 3 else start - 2
    near = list(map(float, before[neighbor : neighbor + 2]))
    for a, b, c, s in zip(xy, fresh, near, edit["shift"], strict=True):
        require(
            0 <= b <= 200 and abs(b - a - s) < 1e-6 and 2 * s == round(2 * s),
            "invalid offset",
        )
        require(a != c or a == b, "changed axis")
    require(
        0 < math.dist(fresh, xy) <= 1.50001 and math.dist(fresh, near) >= 3,
        "outside proposal radius",
    )
    lines[i] = edit["after"]
    return "$".join(lines)


def graft_replay(raw, trial):
    """Check that a proposal edits one literal supported by the recovered component.

    Region and whole-glyph changes stay in the comparison sheet. Only the
    original frozen dependencies are allowed into Studio. A witness is never
    inserted as a new dependency.
    """
    g = trial.get("graft")
    require(g and trial["passes_existing_rule"] is True, "not an eligible local graft")
    require(
        g["kind"] in {"role", "along", "stroke"}
        and len(g["remove"]) == len(g["witness"]) == 1,
        "need a single root stroke",
    )
    i = g["remove"][0]
    lines = raw.split("$")
    require(0 <= i < len(lines), "unknown root stroke")
    before = lines[i]
    after = g["insert"]
    a = before.split(":")
    b = after.split(":")
    j = g["witness"][0]
    evidence = trial["spacing"]["kage"].split("$")
    require(
        0 <= j < len(evidence) and len(evidence) == len(trial["spacing"]["origin"]),
        "missing witness",
    )
    donor = evidence[j]
    t = donor.split(":")
    n = {1: 2, 2: 3, 3: 3, 4: 3, 6: 4, 7: 4}.get(int(a[0]))
    require(
        n and a[0] == b[0] == t[0] and len(a) == len(b) == len(t) == 3 + 2 * n,
        "different primitive",
    )
    require(
        all(0 <= int(x) < 100 for p in [a, b, t] for x in p[1:3]), "modified primitive"
    )
    start, finish, guide = ([float(v) for v in q[3:]] for q in (a, b, t))
    require(
        all(math.isfinite(v) and -8 <= v <= 208 for v in finish),
        "coordinate outside proof canvas",
    )
    require(a != b, "empty edit")
    if g["kind"] == "stroke":
        require(b == t, "different witness")
    elif g["kind"] == "role":
        require(
            start == finish and b[1:3] == t[1:3], "changed coordinates or wrong role"
        )
    else:
        delta = [y - x for x, y in zip(start, finish, strict=True)]
        k = one(j for j, d in enumerate(delta) if abs(d) > 1e-6)
        require(
            n == 2
            and a[:3] == b[:3]
            and 0.49 <= abs(delta[k]) <= 1.50001
            and abs(round(delta[k] * 2) - delta[k] * 2) < 1e-5
            and delta[k] * (guide[k] - start[k]) > 0,
            "not a small shift toward the witness",
        )
        require(
            start[1 - k % 2] == start[3 - k % 2]
            and abs(finish[k % 2] - finish[k % 2 + 2]) >= 3,
            "bent or collapsed stroke",
        )
    lines[i] = after
    updated = "$".join(lines)
    require(updated == g["kage"], "unrelated entries changed")
    return updated, {
        "entry": i,
        "before": before,
        "after": after,
        "witness": donor,
        "parts": trial["fit"]["kage"],
        "kind": g["kind"],
    }


def studio(payload):
    raw = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode()
    return "/kage-editor/#import=" + base64.urlsafe_b64encode(raw).decode().rstrip("=")


class Review:
    def __init__(self, catalog, report, checks):
        self.src = json.loads(catalog)
        self.report = json.loads(report)
        self.checks = json.loads(checks)
        require(
            self.report.get("format") in (1, 2)
            and self.report.get("review_only") is True,
            "not an unapproved report",
        )
        require(
            self.checks.get("format") == self.report["format"]
            and self.checks["report"] == sha256(report).hexdigest(),
            "mismatched print evidence",
        )
        require(
            self.report["source"] == sha256(catalog).hexdigest(),
            "catalog changed; rerun review",
        )
        self.checksum = sha256(checks).hexdigest()
        grids = self.checks["grids"]
        require(
            len(grids) == len({tuple(g) for g in grids}) >= 6
            and all(256 <= size <= 4096 and 0 <= phase < 1 for size, phase in grids),
            "incomplete print grids",
        )

    def proof(self, figure, tile):
        item = one(q for q in self.src["items"] if q["figure_name"] == figure)
        row = one(q for q in self.report["rows"] if q["figure"] == figure)
        component = self.report["format"] == 2
        source = row["composition"]["alternatives"] if component else row["proposals"]
        proposal = one(p for p in source if p["tile"] == tile)
        require(0xE000 < tile <= 0xF8FF, "invalid proof tile")
        require(
            row["eligible"] is True
            and item["reviewer_status"] == row["status"]
            and row["status"] in ELIGIBLE,
            "not an eligible AI draft",
        )
        require(
            item["glyphwiki_name"] == row["name"]
            and int(item["provisional_codepoint_hex"].removeprefix("U+"), 16)
            == row["cp"],
            "glyph changed",
        )
        raw = item["kage"]
        require(row["original"] == digest(raw), "definition changed")
        if component:
            updated, edit = graft_replay(raw, proposal)
            proposal = {
                **proposal,
                "candidate": digest(updated),
                "edit": {"draft": proposal["fit"]["draft"]["id"]},
                "detail": edit,
            }
        else:
            updated = replay(raw, proposal["edit"])
        require(proposal["candidate"] == digest(updated), "proposal changed")
        return item, row, proposal, updated

    def draft(self, figure, tile):
        item, row, proposal, updated = self.proof(figure, tile)
        info = one(
            t
            for t in self.checks["items"]
            if t["figure"] == figure and t["tile"] == tile
        )
        require(
            info["name"] == row["name"]
            and info["status"] == row["status"]
            and info["original"] == row["original"]
            and info["candidate"] == proposal["candidate"]
            and info["edit"] == proposal["edit"],
            "other print candidate",
        )
        if self.report["format"] == 2:
            require(
                info["existing_rule"]
                and not info["print_veto"]
                and info["free_type"] == "stable",
                "failed additional check",
            )
        trial = proposal["proof"]
        require(
            not trial["regressions"] and trial["improvements"],
            "new warnings or no measured fix",
        )
        require(
            info["result"] == "stable"
            and info["stable"]
            and not info["added"]
            and info["grids"] == len(self.checks["grids"]),
            "no repeated fix",
        )
        supported = set()
        for label, kind in info["stable"]:
            require(
                kind
                in {"junction", "opened_counters", "new_counters", "missing_marks"},
                "unknown warning",
            )
            require(
                all(
                    label + "/" + fmt in trial["improvements"] for fmt in ("ttf", "cff")
                ),
                "unconfirmed export",
            )
            require(
                info["hits"].get(label) == 2 * info["grids"]
                if kind != "junction"
                else any(
                    k.startswith(label + "/") and v == 2 * info["grids"]
                    for k, v in info["joins"].items()
                ),
                "unconfirmed site",
            )
            supported.add(label)
        hand = (
            "mincho"
            if "regular" in supported
            else "gothic"
            if "gothic" in supported
            else None
        )
        require(hand, "unavailable in Studio's regular hands")
        deps = dependencies(updated, self.src["dependencies"])
        payload = {
            "v": 1,
            "id": "proof-" + figure + "-" + proposal["candidate"][:10],
            "ref_name": figure,
            "style": hand,
            "cp": item["provisional_codepoint_hex"],
            "font_source": "acgjm",
            "kage": updated,
            "deps": deps,
        }
        return {
            "kind": "unapproved-kage-proof",
            "source": self.report["source"],
            "report": self.checks["report"],
            "checks": self.checksum,
            "figure": figure,
            "status_before": row["status"],
            "stable": info["stable"],
            "edit": proposal.get("detail", info["edit"]),
            "before": item["kage"],
            "studio": payload,
            "url": studio(payload),
        }

    def candidates(self):
        for p in self.checks["items"]:
            if p["result"] == "stable" and any(
                label in ("regular", "gothic") for label, _ in p["stable"]
            ):
                if self.report["format"] == 2:
                    row = one(
                        r for r in self.report["rows"] if r["figure"] == p["figure"]
                    )
                    q = one(
                        v
                        for v in row["composition"]["alternatives"]
                        if v["tile"] == p["tile"]
                    )
                    if (q.get("graft") or {}).get("kind") not in {
                        "role",
                        "along",
                        "stroke",
                    }:
                        continue
                    draft = self.draft(p["figure"], p["tile"])
                    yield {**p, "edit": draft["edit"]}
                else:
                    yield p


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for field in ("catalog", "report", "checks"):
        p.add_argument(field, type=Path)
    p.add_argument("--glyph")
    p.add_argument(
        "--tile", type=int, help="proof tile in decimal, choose from the printed list"
    )
    p.add_argument("--out", type=Path)
    args = p.parse_args()
    review = Review(
        args.catalog.read_bytes(), args.report.read_bytes(), args.checks.read_bytes()
    )
    if not args.glyph and args.tile is None and args.out is None:
        for item in review.candidates():
            print(item["figure"], item["tile"], item["edit"]["after"], item["stable"])
        return
    require(
        args.glyph and args.tile is not None and args.out,
        "choose --glyph, --tile and a new --out file",
    )
    data = review.draft(args.glyph, args.tile)
    with args.out.open("x") as out:
        json.dump(data, out, ensure_ascii=False, indent=1)
        out.write("\n")
    print(args.out, data["kind"], data["figure"], data["edit"]["after"])


if __name__ == "__main__":
    main()
