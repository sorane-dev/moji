"""Set static SVG specimens of all glyphs, including unencoded forms.

Each sheet has 8 by 8 cells. The viewer crops a page using its CSS background,
which also works offline without a web server. No font files or JavaScript
are embedded in the pages. All columns share the same em and baseline.
"""

from __future__ import annotations

import errno
import json
import shutil
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory

from fontTools.ttLib import TTFont
from noto_parts import check, sha

from ... import plates
from ...repertoire import mapping

GRID = 8
PAGE = GRID**2
REVISION = 1
# The left edge of an advance is NOT necessarily the edge of the ink.
# Give even zero-width marks, shoulders and long ligatures space on the sheet.
CELL_EM = 2
BASE_4096 = 3605


def paint(font, start, stop, info, *, selected=None):
    em = font["head"].unitsPerEm
    cell = CELL_EM * em
    grid = cell * GRID
    y0 = cell / 2 + (BASE_4096 / 4096 - 0.5) * em
    glyphs, table = font.getGlyphSet(), font["glyf"]
    index = "GID" if selected is None else "cell"
    svg = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="2048" height="2048" viewBox="0 0 {grid} {grid}" fill="#172522">',
        f"<title>{info['key']} {index} {start}–{stop - 1}</title>",
    ]
    for slot in range(start, stop):
        gid = slot if selected is None else selected[slot]
        n = font.getGlyphName(gid)
        d, width = plates.path(glyphs, table, n)
        info["advance"].append(width)
        if not d:
            info["blank"].append(slot)
            continue
        g = table[n]
        lsb = font["hmtx"][n][1]
        overhang = (
            max(
                width / 2 - lsb,
                g.xMax - g.xMin + lsb - width / 2,
                g.yMax - (y0 - cell / 2),
                y0 - cell / 2 - g.yMin,
            )
            / em
        )
        # Store a per-glyph factor only for unusually wide marks and ligatures.
        # The UI restores it for all columns of this comparison.
        factor = min(1.0, 0.96 / overhang) if overhang > 0 else 1.0
        if factor < 1:
            info["scale"][slot] = round(factor, 8)
        row, col = divmod(slot - start, GRID)
        x = (col + 0.5) * cell - width * factor / 2
        y = (row + 0.5) * cell + (y0 - cell / 2) * factor
        svg.append(
            f'<path id="g{gid}" transform="translate({x:.8f} {y:.8f}) scale({factor:.8f} -{factor:.8f})" d="{d}"/>'
        )
    svg.append("</svg>")
    return "\n".join(svg) + "\n"


def publish(dest, target, files):
    """A concurrent proof may finish the same immutable cache entry first."""
    try:
        dest.rename(target)
    except OSError as error:
        if error.errno not in (errno.EEXIST, errno.ENOTEMPTY):
            raise
        check(
            (target / "index.json").is_file()
            and sha(target / "index.json") == sha(dest / "index.json"),
            "Concurrent specimen metadata differs",
        )
        for name, value in files.items():
            check(sha(target / name) == value, f"Damaged specimen {name}")


def pages(config):
    key, path, member, digest, cache = config
    target = cache / f"r{REVISION}-{key}-{digest}"
    record = target / "index.json"
    if record.is_file():
        info = json.loads(record.read_text(encoding="utf8"))
        check(
            info["key"] == key
            and info["sha256"] == digest
            and info["member"] == member,
            "Wrong specimen cache",
        )
        for name, value in info["files"].items():
            check(sha(target / name) == value, f"Damaged specimen {name}")
        return target, info
    cache.mkdir(exist_ok=True, parents=True)
    check(sha(path) == digest, f"Unexpected font {key}")
    with (
        TemporaryDirectory(dir=cache) as temporary,
        TTFont(path, fontNumber=member, lazy=True) as font,
    ):
        if "fvar" in font:
            check(
                [(a.axisTag, a.defaultValue) for a in font["fvar"].axes]
                == [("wght", 400)],
                "Expected default Regular",
            )
        count = len(font.getGlyphOrder())
        dest = Path(temporary) / key
        dest.mkdir()
        info = {
            "key": key,
            "member": member,
            "name": font["name"].getDebugName(4),
            "version": font["name"].getDebugName(5),
            "count": count,
            "em": font["head"].unitsPerEm,
            "sha256": digest,
            "files": {},
            "blank": [],
            "scale": {},
            "advance": [],
        }
        for start in range(0, count, PAGE):
            sheet = paint(font, start, min(start + PAGE, count), info)
            output = dest / f"{start // PAGE}.svg"
            output.write_text(sheet, encoding="utf8")
            info["files"][output.name] = sha(output)
        check(len(info["advance"]) == count, "Missing proof glyphs")
        (dest / record.name).write_text(
            json.dumps(info, ensure_ascii=False), encoding="utf8"
        )
        publish(dest, target, info["files"])
    print(key, count, "glyphs", len(info["files"]), "pages", flush=True)
    return target, info


def render(faces, cache, out, jobs):
    tasks = [(key, *config, cache) for key, config in faces.items()]
    result = {}
    with ProcessPoolExecutor(max_workers=jobs) as pool:
        for target, info in pool.map(pages, tasks):
            key = info["key"]
            folder = out / key
            folder.mkdir(parents=True)
            for name in info.pop("files"):
                shutil.copyfile(target / name, folder / name)
            result[key] = info
    return result


def previous(before, faces, specs, figures, output, expected):
    """Pack changed glyphs without copying all of the former collection.

    changes.audit already checked the stability of the previous input map.
    Guard each registered sequence again before using its old slot. Cell
    numbers in a compact sheet are local, never substitute them for GIDs.
    """
    check(sha(before) == expected, "Previous proof changed while comparing")
    selected = set(figures)
    result = {}
    for prefix, key in (("MJ", "om"), ("GJ", "og")):
        rows = [
            (label, code, gid)
            for label, code, _, _, gid in specs
            if label.startswith(prefix) and label in selected
        ]
        if not rows:
            continue
        member = faces[key][1]
        with TTFont(before, fontNumber=member, lazy=True) as font:
            codes = mapping(font)
            ids = []
            for label, code, gid in rows:
                check(
                    code in codes and font.getGlyphID(codes[code]) == gid,
                    "Wrong prior input for " + label,
                )
                ids.append(gid)
            check(len(set(ids)) == len(ids), "Shared GID in prior review")
            info = {
                "key": "previous-" + key,
                "member": member,
                "name": "文選明朝 OFL 前回 " + prefix,
                "count": len(rows),
                "em": font["head"].unitsPerEm,
                "gids": ids,
                "blank": [],
                "advance": [],
                "scale": {},
            }
            folder = output / info["key"]
            folder.mkdir()
            for start in range(0, len(ids), PAGE):
                sheet = paint(
                    font, start, min(start + PAGE, len(ids)), info, selected=ids
                )
                (folder / f"{start // PAGE}.svg").write_text(sheet, encoding="utf8")
            result[key] = info
    check(
        sum(v["count"] for v in result.values()) == len(figures), "Missing prior figure"
    )
    return result
