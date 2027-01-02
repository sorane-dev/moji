"""Reproof registered MJ forms across static fonts, collections and weight axes.

Read-only. The checklist describes shapes, never contours, font-specific
GIDs, variation deltas or placement. The optional raster probes are deliberately
narrow triage aids. They do not decide which shape is correct for a figure.
"""

from __future__ import annotations

import argparse
import base64
import csv
import re
from collections import Counter
from dataclasses import dataclass
from html import escape
from pathlib import Path
from tempfile import TemporaryDirectory

import cv2
import freetype as ft
import numpy as np
from bunsen_gothic.gothic_quality import render
from fontTools.ttLib import TTFont
from noto_parts import check, sha

from . import figure_probes as extra
from .repertoire import mapping, sequence

TABLE = Path(__file__).with_name("figure-checks.tsv")
HEADER = ("figure", "sequence", "component", "expected", "probe")
PROBES = {
    "walk1",
    "walk2",
    "frame3",
    "crownR",
    "crownC",
    "joined-crown",
    *extra.EXPECTED,
}


def probes(spec):
    return spec.split("+") if spec else []


@dataclass(frozen=True)
class Form:
    figure: str
    codes: tuple[int, ...]
    component: str
    expected: str
    probe: str = ""


def forms(path=TABLE):
    result = {}
    keys = set()
    with path.open(encoding="utf8", newline="") as fp:
        it = csv.reader(fp, delimiter="\t")
        check(tuple(next(it, ())) == HEADER, "Wrong figure checklist header")
        for label, text, part, expected, probe in it:
            codes = tuple(int(s.removeprefix("U+"), 16) for s in text.split())
            check(
                re.fullmatch(r"MJ[0-9]{6}", label) and label not in result,
                f"Duplicate or invalid MJ number {label}",
            )
            check(
                len(codes) in (1, 2)
                and sequence(codes) == text
                and 0 <= codes[0] <= 0x10FFFF
                and not 0xD800 <= codes[0] <= 0xDFFF
                and (
                    len(codes) == 1
                    or 0xE0100 <= codes[1] <= 0xE01EF
                    or 0xFE00 <= codes[1] <= 0xFE0F
                )
                and codes not in keys,
                f"Invalid or duplicate input {label}: {text}",
            )
            tests = probes(probe)
            check(
                part.strip()
                and expected.strip()
                and set(tests) <= PROBES
                and len(tests) == len(set(tests)),
                f"Incomplete checklist {label}",
            )
            if {"left-branch", "no-left-branch"}.intersection(tests):
                check(part in extra.BRANCHES, f"Missing branch location {label}")
            result[label] = Form(label, codes, part, expected, probe)
            keys.add(codes)
    check(result, "Empty checklist")
    return result


def verify(selected, registry):
    """Check the sequence separately. A default glyph is not a figure ID."""
    index = {}
    with registry.open(encoding="utf8", newline="") as fp:
        for row in csv.DictReader(fp, delimiter="\t"):
            label = row["id"]
            check(label not in index, f"Repeated registry figure {label}")
            index[label] = row["sequence"]
    for label, item in selected.items():
        check(index.get(label) == sequence(item.codes), f"Unexpected sequence {label}")
    return index


def resolve(item, names, codes):
    """Do not fall back to a scalar if the required IVS is unavailable."""
    named = names.get(item.figure)
    encoded = codes.get(item.codes)
    if named is not None:
        if encoded is not None and len(item.codes) > 1 and named != encoded:
            return None, "conflict"
        return named, "post"
    if encoded is None or not encoded:
        return None, "missing"
    return encoded, "UVS" if len(item.codes) > 1 else "scalar"


def dots(bitmap):
    """Count free marks in the upper left of a full-size movement radical.

    160 ppem, origin -4, baseline 145. Ignore minuscule connected components.
    Return no estimate on contact, missing marks or ambiguous spacing.
    """
    check(bitmap.shape == (168, 168), "Expected 160 ppem with four pixels of padding")
    mask = (bitmap >= 89).astype(np.uint8)
    stats = cv2.connectedComponentsWithStats(mask, connectivity=8)[2]
    marks = sorted(
        (int(y), int(x))
        for x, y, w, h, area in stats[1:]
        if 7 <= x <= 35
        and 6 <= y < 61
        and 12 <= h <= 39
        and 12 <= w <= 43
        and 85 <= area <= 600
    )
    if not marks or marks[0][0] > 26:
        return None
    if len(marks) == 1:
        return 1
    if (
        len(marks) == 2
        and 19 <= marks[1][0] - marks[0][0] <= 43
        and -19 <= marks[1][1] - marks[0][1] <= 8
    ):
        return 2
    return None


def bars(bitmap):
    """Count crossings to the left and right of the long stem in MJ031204.

    Include the floor of the enclosure. Ignore the stem itself and both
    outer uprights. Require a consensus across each band independently.
    """
    check(bitmap.shape == (168, 168), "Unexpected probe size")
    mask = bitmap >= 100
    sides = []
    for cols in (mask[:, 55:70], mask[:, 98:113]):
        crossings = np.count_nonzero(cols[1:] & ~cols[:-1], axis=0)
        n, agreement = Counter(map(int, crossings)).most_common(1)[0]
        if agreement < 11 or not n:
            return None
        sides.append(n)
    return sides[0] if sides[0] == sides[1] else None


def crown(bitmap, probe):
    """Check for a clear slot between adjacent horizontal shoots at the top."""
    check(bitmap.shape == (168, 168), "Unexpected probe size")
    centre = {"crownR": 106, "crownC": 84}[probe]
    band = bitmap[17:43] >= 100
    if probe == "crownC":
        # A full-width crown has long outer branches. Stop at their first
        # shared row to exclude a horizontal below a low crown (MJ055258).
        left = band[:, centre - 55 : centre - 35].sum(axis=1)
        right = band[:, centre + 36 : centre + 56].sum(axis=1)
        hit = np.flatnonzero((left >= 13) & (right >= 13))
        if not len(hit):
            return None
        band = band[: hit[0] + 2]
    x = band[:, centre - 34 : centre + 35]
    if not (x[:, :18].any() and x[:, -18:].any()):
        return None
    mid = x[:, 19:50]
    if np.any(np.all(mid, axis=1)):
        return "joined"
    clear = ~np.any(mid, axis=0)
    # A crown spanning the full em sometimes leaves only a two-pixel
    # opening between its serifs, even in the reference (MJ046606).
    width = 2 if probe == "crownC" else 5
    if np.any(
        np.convolve(clear.astype(int), np.ones(width, dtype=int), mode="valid") == width
    ):
        return "separate"
    return None


def observation(name, part, image):
    if name in ("walk1", "walk2"):
        return dots(image), name[-1]
    if name == "frame3":
        return bars(image), "3"
    if name in ("crownR", "crownC"):
        return crown(image, name), "separate"
    if name == "joined-crown":
        return crown(image, "crownC"), "joined"
    return extra.observe(name, part, image), extra.EXPECTED[name]


def measure(item, image):
    if not item.probe:
        return "", "visual"
    observations = []
    states = set()
    for name in probes(item.probe):
        result, goal = observation(name, item.component, image)
        states.add(
            "uncertain"
            if result is None
            else "match"
            if str(result) == goal
            else "check"
        )
        observations.append("" if result is None else str(result))
    # A difference takes precedence over a second, inconclusive probe.
    status = next(
        status for status in ("check", "uncertain", "match") if status in states
    )
    return "+".join(observations), status


class Sample:
    """An independent font instance with its own cmap, names and glyph order."""

    def __init__(self, path, member, weight):
        check(member >= 0, "Negative collection member")
        with path.open("rb") as stream:
            check(
                member == 0 or stream.read(4) == b"ttcf",
                "Member index for standalone font",
            )
        self.member, self.weight = member, weight
        self.digest = sha(path)
        self.face = ft.Face(str(path), index=member)
        with TTFont(path, fontNumber=member, lazy=True) as font:
            self.name = (
                font["name"].getDebugName(16)
                or font["name"].getDebugName(1)
                or path.name
            )
            axis = {a.axisTag: a for a in font["fvar"].axes} if "fvar" in font else {}
            reverse = font.getReverseGlyphMap()
            self.names = {
                n.upper(): g
                for n, g in reverse.items()
                if re.fullmatch(r"MJ[0-9]{6}", n, re.IGNORECASE)
            }
            self.named_gids = set(self.names.values())
            self.lookup = {k: reverse[n] for k, n in mapping(font).items()}
            if "wght" in axis:
                a = axis["wght"]
                check(
                    a.minValue <= weight <= a.maxValue,
                    f"Outside wght range of {path.name}",
                )
                coords = [
                    weight if tag == "wght" else z.defaultValue
                    for tag, z in axis.items()
                ]
                self.face.set_var_design_coords(coords)
            else:
                check(
                    "OS/2" in font and font["OS/2"].usWeightClass == weight,
                    f"Not a {weight} font: {path.name}",
                )

    def get(self, item):
        gid, route = resolve(item, self.names, self.lookup)
        if gid is None:
            return None, route, None
        if route != "post" and gid in self.named_gids:
            return None, "conflict", None
        return gid, route, render(self.face, gid, 160, pad=4, baseline=145)


def image_tag(image):
    ok, png = cv2.imencode(".png", 255 - image)
    check(ok, "PNG encoding failed")
    return (
        '<img alt="" loading="lazy" width="168" height="168" src="data:image/png;base64,'
        + base64.b64encode(png).decode("ascii")
        + '">'
    )


LEGEND = {
    "visual": "目視項目",
    "uncertain": "測定保留",
    "match": "測定値が一致",
    "check": "測定値に差",
    "missing": "該当なし",
    "conflict": "番号と入力が不一致",
    "blank": "空白",
}
HEAD = """<!doctype html>
<html lang="ja"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>文字図形別の校正見本</title>
<style>
:root{font:15px/1.65 system-ui,sans-serif;color:#202728;background:#f5f3ef}
body{margin:2rem clamp(.65rem,4vw,5rem)}h1{font:600 1.8rem/1.3 serif}
a{color:#005c57}p{max-width:60em}table{border-collapse:separate;border-spacing:0;background:white}
th,td{padding:.7rem .9rem;border-bottom:1px solid #ddd;vertical-align:middle}
td{text-align:center}th{text-align:left;min-width:15em;max-width:20em}
thead th{position:sticky;top:0;background:#1d4845;color:white;text-align:center;min-width:10em}
td img{display:block;margin:auto}small,code{display:block;font:normal .82rem/1.8 system-ui}
tr:target{outline:3px solid #ad994e}td.warn{background:#ffebdf;color:#902f14}
</style>
<h1>文字図形別の校正見本</h1>
<p>文字図形番号ごとに収録位置を引き直し、指定した太さで描画しました。
post はグリフ名、UVS は異体字列、scalar は単独の符号位置での照合です。単独入力は対象書体が同じ文字図形を意図しているかご確認ください。異体字列がない場合に既定字形を補うことはしません。</p>
<p>測定結果は指定した部分に限ります。草冠の中央、隹の短い画の向き、龜の縦画と横画、しんにょうの独立点、横画の本数などを調べます。MJ031204 は凵の底を含みます。囲みの内側の交差と点は、点の先が交差に触れていても数えます。一致しても、点の接触や他の部品は目視でご確認ください。
<a href="mapping.tsv">底本と照合結果を保存</a></p>
"""


def description(name, value):
    if not value:
        return "判別保留"
    if name in extra.figure_garments.EXPECTED:
        return (
            extra.NAMES[name]
            + " "
            + {
                "out": "左右に開く",
                "in": "内に寄る",
                "curve": "曲げる",
                "point": "角が出る",
                "closed": "左を閉じる",
                "open": "左が開く",
                "stem": "縦画を下へ出す",
                "dot": "点",
                "level": "水平",
                "four": "左右二本ずつ",
                "few": "横画が少ない",
                "end": "折れ",
                "through": "左へ出す",
                "bar": "横画",
                "dots": "点と払い",
                "one": "囲みの内はつながる",
                "three": "三つに割る",
                "both": "折れが二つ",
                "apart": "折れなし",
            }[value]
        )
    if name in extra.figure_marks.EXPECTED:
        return extra.figure_marks.DESCRIPTION[value]
    if name in extra.figure_bridges.EXPECTED:
        return extra.figure_bridges.DESCRIPTION[value]
    if name in extra.figure_right.EXPECTED:
        return extra.figure_right.DESCRIPTION[value]
    if name in extra.figure_hundreds.EXPECTED:
        return extra.figure_hundreds.DESCRIPTION[value]
    if name in extra.figure_left.SIDES:
        return {
            "衤": "衤（短い左払いあり）",
            "礻": "礻（短い左払いなし）",
            "示": "示（中央の縦画と左右の画）",
        }[value]
    if name in extra.figure_left.EXPECTED:
        return (
            "偏の上部は"
            + {"dot": "点", "vertical": "縦画", "bars": "横画が二本"}[value]
        )
    if name in extra.figure_chives.LOCATIONS:
        top, foot = value.split("-")
        return (
            "韭の二本の縦画を上で"
            + {"open": "離す", "joined": "つなぐ"}[top]
            + "、底は"
            + {"rise": "右上がり", "flat": "水平"}[foot]
        )
    if name in extra.figure_chives.EXPECTED:
        return (
            extra.NAMES[name]
            + " "
            + {
                "across": "横画が貫く",
                "short": "横画は手前まで",
                "above": "上でつなぐ",
                "below": "下でつなぐ",
                "level": "水平",
                "link": "両端まで通る",
                "sloped": "左払い",
            }[value]
        )
    if name in extra.figure_boats.EXPECTED:
        middle, angle = value.split("-")
        return (
            "舟 "
            + {
                "dot": "上下とも点",
                "post": "上が点で下が縦画",
                "split": "上下に分かれた縦画",
                "through": "中央を貫通",
                "empty": "中は横画だけ",
            }[middle]
            + "、横画は"
            + {"rise": "右上がり", "flat": "水平"}[angle]
        )
    if name in extra.figure_feathers.EXPECTED:
        if value.isdecimal():
            return "各鉤の左払い " + value + "本"
        return (
            extra.NAMES[name]
            + " "
            + {
                "sweeps": "左払い二本",
                "dots": "点と右上がり",
                "open": "横画二本を離す",
                "bars": "横画二本をつなぐ",
                "mixed": "左右で異なる",
                "straight": "止める",
                "hooked": "はねる",
            }[value]
        )
    if name in extra.figure_walk.EXPECTED:
        return "しんにょう " + value + "点"
    if name in extra.figure_panels.PANELS:
        return "囲みの交差の周囲 " + value + "点"
    if name in extra.figure_zhou.EXPECTED:
        return (
            "周の中の縦画 "
            + {"stop": "横画で止まる", "extend": "横画を貫く", "meet": "口まで届く"}[
                value
            ]
        )
    if name in extra.figure_food.EXPECTED:
        return (
            extra.NAMES[name]
            + " "
            + {
                "post": "縦画",
                "bar": "横画",
                "dot": "点",
                "bars": "横画二本",
                "rise": "右上がりと払い",
            }[value]
        )
    if name in extra.figure_hemp.EXPECTED:
        return "麻の中 " + {"trees": "林", "stems": "𣏟"}[value]
    if name in extra.figure_edges.EXPECTED:
        return (
            extra.NAMES[name]
            + " "
            + extra.figure_edges.LEVELS[name.split("-")[1]][value]
        )
    if name in extra.figure_turtle.EXPECTED:
        return (
            extra.NAMES[name]
            + " "
            + {
                "0": "なし",
                "1": "1本",
                "2": "2本",
                "short": "底から離れる",
                "through": "底まで届く",
                "level": "左と同じ高さ",
                "higher": "左より高い",
                "apart": "中央で分かれる",
                "span": "つながる",
                "gap": "離れる",
                "join": "つながる",
                "cross": "交差あり",
                "horizontal": "横画あり",
                "long": "長い",
                "brief": "短い",
            }[value]
        )
    if name in extra.NAMES:
        return extra.NAMES[name] + " " + extra.VALUES.get(value, value + "本")
    if name in ("crownR", "crownC", "joined-crown"):
        return "草冠の中央に空き" if value == "separate" else "草冠の中央が連続"
    if name == "frame3":
        return "横切る画 " + value + "本"
    return "しんにょう " + value + "点"


def caption(item, observed):
    if not item.probe or not observed:
        return ""
    return "　" + "、".join(
        description(n, v)
        for n, v in zip(probes(item.probe), observed.split("+"), strict=True)
    )


def proof(items, samples, out):
    counts = Counter()
    with (
        (out / "mapping.tsv").open("w", encoding="utf8", newline="") as t,
        (out / "index.html").open("w", encoding="utf8") as doc,
    ):
        w = csv.writer(t, delimiter="\t", lineterminator="\n")
        w.writerow(
            [
                *HEADER,
                "font",
                "sha256",
                "face",
                "weight",
                "gid",
                "via",
                "observed",
                "status",
            ]
        )
        doc.write(HEAD + "<table><thead><tr><th>文字図形と確認箇所</th>")
        for s in samples:
            doc.write(
                f"<th>{escape(s.name)}<small>{s.weight} · face {s.member} · {s.digest[:10]}</small></th>"
            )
        doc.write("</tr></thead><tbody>")
        for item in items:
            label = item.figure
            doc.write(
                f'<tr id="{label}"><th><a href="#{label}">{label}</a>　{escape(item.component)}<code>{sequence(item.codes)}</code>{escape(item.expected)}</th>'
            )
            for s in samples:
                gid, via, image = s.get(item)
                if image is None:
                    observed, state = "", via
                elif not image.any():
                    observed, state = "", "blank"
                else:
                    observed, state = measure(item, image)
                counts[state] += 1
                w.writerow(
                    [
                        label,
                        sequence(item.codes),
                        item.component,
                        item.expected,
                        item.probe,
                        s.name,
                        s.digest,
                        s.member,
                        s.weight,
                        gid,
                        via,
                        observed,
                        state,
                    ]
                )
                doc.write(
                    "<td>" if state in ("visual", "match") else '<td class="warn">'
                )
                if image is not None:
                    doc.write(image_tag(image) + f"<small>{via} · GID {gid}</small>")
                doc.write(
                    "<small>"
                    + LEGEND[state]
                    + caption(item, observed)
                    + "</small></td>"
                )
            doc.write("</tr>\n")
        doc.write("</tbody></table></html>\n")
    return counts


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument(
        "--font",
        nargs=3,
        metavar=("PATH", "FACE", "WEIGHT"),
        required=True,
        action="append",
    )
    p.add_argument("--registry", type=Path)
    p.add_argument("--table", type=Path, default=TABLE)
    p.add_argument("--id", nargs="+", dest="ids")
    p.add_argument("--component")
    p.add_argument("--probes-only", action="store_true")
    p.add_argument("--out", type=Path, required=True)
    p.add_argument(
        "--strict",
        action="store_true",
        help="Fail on missing mappings or unresolved probes",
    )
    args = p.parse_args()
    items = forms(args.table)
    if args.registry:
        verify(items, args.registry)
    names = args.ids or items
    check(set(names) <= items.keys(), "Unknown MJ number")
    rows = [
        items[i]
        for i in dict.fromkeys(names)
        if (not args.component or args.component in items[i].component)
        and (not args.probes_only or items[i].probe)
    ]
    check(rows, "No matching figures")
    check(not args.out.exists(), "Choose a new directory")
    samples = [
        Sample(Path(path), int(member), int(weight))
        for path, member, weight in args.font
    ]
    args.out.parent.mkdir(exist_ok=True, parents=True)
    with TemporaryDirectory(dir=args.out.parent) as td:
        folder = Path(td) / "proof"
        folder.mkdir()
        totals = proof(rows, samples, folder)
        folder.rename(args.out)
    print(len(rows), "figures ×", len(samples), "samples", dict(totals))
    if args.strict and totals.keys() - {"match", "visual"}:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
