"""Map the original MJ glyph order to exact alternates or one of two adapters."""

from __future__ import annotations

import json
from collections import Counter
from dataclasses import dataclass
from itertools import combinations
from pathlib import Path

import cv2
import freetype as ft
import numpy as np
from fontTools.ttLib import TTFont

if __package__:
    from .build_v2_gothic import extract_vert_map
    from .gothic_bench import predict
    from .gothic_cache import Chunk, fingerprint
    from .gothic_data import digest
    from .gothic_fit import edge
    from .gothic_quality import ink, render, soft_iou
else:
    from build_v2_gothic import extract_vert_map
    from gothic_bench import predict
    from gothic_cache import Chunk, fingerprint
    from gothic_data import digest
    from gothic_fit import edge
    from gothic_quality import ink, render, soft_iou


@dataclass(frozen=True)
class Sources:
    proto: Path

    @property
    def mj(self):
        return self.proto / "sources/ipamj/ipamjm.ttf"

    def ipa(self, style):
        return self.proto / f"sources/ipaex/IPAexfont00401/ipaex{style}.ttf"

    def plan(self):
        rows = json.loads((self.proto / "classification.json").read_text())["rows"]
        paths = [self.mj, self.ipa("m"), self.ipa("g")]
        faces = [ft.Face(str(p)) for p in paths]
        if any(face.units_per_EM != 2048 for face in faces):
            raise ValueError("Expected 2048 units per em")
        with (
            TTFont(paths[0]) as mj,
            TTFont(paths[1]) as mincho,
            TTFont(paths[2]) as gothic,
        ):
            if [(r["gid"], r["name"]) for r in rows] != list(
                enumerate(mj.getGlyphOrder())
            ):
                raise ValueError("Classification is for a different version of IPAmj")
            # Do not overwrite vertical forms already copied from the Gothic teacher.
            vm, vg = extract_vert_map(mj), extract_vert_map(gothic)
            vertical = {
                vm[row["name"]]
                for row in rows
                if row["tier"].startswith("tier1_")
                and row["name"] in vm
                and gothic.getGlyphName(row["exg_gid"]) in vg
            }
            shared = set(mincho.getGlyphOrder()) & set(gothic.getGlyphOrder())
            result = {}
            for r in rows:
                gid, name = r["gid"], r["name"]
                if not r["tier"].startswith("tier2_") or name in vertical:
                    continue
                # The three fonts use the same aj names for a subset of unencoded
                # alternate forms. A matching name alone does not establish identity.
                if name.startswith("aj") and name in shared:
                    source, teacher, target = (
                        render(face, font.getGlyphID(name))
                        for face, font in zip(faces, (mj, mincho, gothic), strict=True)
                    )
                    if (
                        ink(source)
                        and ink(target)
                        and soft_iou(source, teacher) >= 0.98
                    ):
                        result[gid] = ("ipa", name)
                        continue
                # Includes the alternate and marked hentaigana with no standalone cmap.
                result[gid] = ("kana" if name.startswith("mj090") else "general", name)
            return result


def accent(name, image):
    """Return a separated mark and its bounding box, or fail on an ambiguous match."""
    half = name.endswith("_309a")
    if not half and not name.endswith("_3099"):
        return None
    _, labels, stats, _ = cv2.connectedComponentsWithStats(
        (image >= 128).astype(np.uint8), connectivity=8
    )
    choices = []
    for i, (x, y, w, h, a) in enumerate(stats[1:], 1):
        if x < 112:
            continue
        if half:
            if 45 <= w <= 53 and 45 <= h <= 53 and 1010 <= a <= 1110:
                choices.append(i)
        elif 34 <= w <= 41 and 34 <= h <= 41 and 560 <= a <= 640:
            choices.append(i)
    if half:
        matches = [(i,) for i in choices]
    else:
        matches = []
        for i, j in combinations(choices, 2):
            dx, dy = stats[i, :2] - stats[j, :2]
            if 16 <= abs(dx) <= 32 and 6 <= abs(dy) <= 23 and dx * dy < 0:
                matches.append((i, j))
    if len(matches) != 1:
        raise ValueError(f"Ambiguous voicing mark in {name}")
    mark = np.isin(labels, matches[0]).astype(np.uint8)
    box = cv2.boundingRect(mark)
    # Clear antialiasing next to the selected ink without erasing a neighbouring stroke.
    halo = (cv2.dilate(mark, np.ones((3, 3), np.uint8)) > 0) & (labels == 0)
    body = np.where(halo | (mark > 0), 0, image).astype(np.uint8)
    return body, 0x309C if half else 0x309B, box


def source_image(face, gid, name, padded):
    img = render(face, gid, pad=32 if padded else 0)
    if name.endswith(("_3099", "_309a")):
        area = img[32:-32, 32:-32] if padded else img
        area[:] = accent(name, area)[0]
    if padded:
        return cv2.resize(img, (256, 256), interpolation=cv2.INTER_AREA)
    return img


def prediction_sets(args, plan, *, infer):
    """A padded retry must include the true ink outside the em."""
    source = Sources(args.proto).mj
    face = ft.Face(str(source))
    for domain, models in (("kana", [args.kana]), ("general", args.model)):
        gids = [i for i, (d, _) in plan.items() if d == domain]
        for padded in (False, True):
            border = []
            key = fingerprint(
                models[0],
                source,
                args.transfer,
                kind="gothic-v1",
                domain=domain,
                others=[digest(p) for p in models[1:]],
                device=args.device,
                padded=padded,
                preprocessing=digest(Path(__file__)),
            )
            for start in range(0, len(gids), 1024):
                ids = tuple(gids[start : start + 1024])
                tag = "border" if padded else "plain"
                path = args.out / "predictions" / f"{domain}-{tag}-{start:05d}.npz"
                chunk = Chunk(path, key, ids)
                try:
                    data = chunk.read()
                except ValueError:
                    if not infer:
                        raise
                    src = np.stack(
                        [source_image(face, i, plan[i][1], padded) for i in ids]
                    )
                    y = predict(models, src, device=args.device, transfer=args.transfer)
                    chunk.write(src=src, pred=y)
                    data = {"src": src, "pred": y}
                    print(f"{path.name}: {len(ids)}", flush=True)
                if not padded:
                    border.extend(
                        i
                        for i, mask in zip(ids, data["pred"], strict=True)
                        if edge(cv2.GaussianBlur(mask, (0, 0), 0.75))
                    )
                yield chunk, padded, data
            gids = border


def infer_all(args):
    plan = Sources(args.proto).plan()
    print(dict(Counter(k for k, _ in plan.values())), flush=True)
    count = Counter()
    for chunk, padded, _ in prediction_sets(args, plan, infer=True):
        count["border" if padded else "plain"] += len(chunk.gids)
    print(dict(count), flush=True)
