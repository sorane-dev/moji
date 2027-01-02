"""Write complete cross-font proof indexes and per-ID correspondence reports."""

from __future__ import annotations

import csv
import json
from collections import Counter

from fontTools import unicodedata as ud
from fontTools.ttLib import TTFont
from noto_parts import check, sha

from ... import plates
from ...repertoire import decode, read_ivs, sequence
from .. import sources
from .analysis import alternatives, default_differences, default_widths, gap
from .inputs import FACES, Inventory, aligned, token

# Bits used in the portable viewer. Keep the bit meanings in metadata too.
FLAGS = {
    name: 1 << i
    for i, name in enumerate(
        (
            "han",
            "variation",
            "pup",
            "gj",
            "default",
            "admin",
            "replaced",
            "chinese",
            "parts",
            "individual",
            "nonhan",
            "secondary",
            "added",
            "feature",
            "unencoded",
            "orphan",
            "unmatched",
            "additional",
            "ivs",
            "hentaigana",
            "legacy",
            "vertical",
            "full_em",
        )
    )
}


def askey(s):
    return tuple(map(decode, s.split()))


def emit(path, field, item):
    raw = json.dumps(item, ensure_ascii=False, separators=(",", ":"))
    # Data are literal JSON in a standalone, same-origin script. This also
    # permits opening the downloaded proof directly under file://.
    payload = (
        raw.replace("<", "\\u003c")
        .replace("\u2028", "\\u2028")
        .replace("\u2029", "\\u2029")
    )
    path.write_text(f"globalThis.{field}={payload};\n", encoding="utf8")
    check(path.stat().st_size < 24 * 1024**2, f"Large proof index: {path.name}")


def character(cp):
    block = ud.block(chr(cp))
    return block.startswith(("CJK Unified Ideographs", "CJK Compatibility Ideographs"))


def registry(path, books):
    primary, ids, restored = {}, {}, set()
    for r in plates.tsv(path):
        name = r["id"]
        face = "om" if name.startswith("MJ") else "og"
        gid = int(r["gid"])
        k = askey(r["sequence"])
        check(
            books[face].codes.get(k) == gid and k not in primary, "Wrong registry input"
        )
        primary[k] = name
        slot = token(face, gid)
        check(slot not in ids, "Duplicate registry assignment")
        ids[slot] = name
        if r.get("method_004") == "base":
            restored.add(slot)
    check(len(primary) == len(set(primary.values())) == 68549, "Unexpected registry")
    check(not restored or len(restored) == 34928, "Incomplete historic coverage")
    return primary, ids, restored


def origins(folder, books):
    items = {}
    for name in ["Serif.tsv", "unencoded.tsv"]:
        for r in plates.tsv(folder / "DATA" / name):
            key = {"MJ": "om", "GJ": "og", "NS": "on"}[r["face"]]
            gid = int(r["gid"])
            slot = token(key, gid)
            check(
                slot not in items and gid < len(books[key].names), "Inconsistent ledger"
            )
            items[slot] = [r["method"], r["source"]]
    for key in ("om", "og", "on"):
        if key in books:
            check(
                all(token(key, gid) in items for gid in range(len(books[key].names))),
                f"Missing source {key}",
            )
    return items


def flags(k, tag, aux, slots, method, src, changed, primary, restored):
    active = set()
    _i, _, o, a = slots
    if tag:
        active.add("orphan" if tag == "gid" else "feature")
        if tag.endswith(("vert", "vrt2")):
            active.add("vertical")
    if k:
        cp = k[0]
        if character(cp):
            active.add("han")
        elif ud.category(chr(cp)) != "Co":
            active.add("nonhan")
        if ud.category(chr(cp)) == "Co":
            active.add("pup")
        if not tag:
            if len(k) == 2:
                active.add("variation")
                if k[1] >= 0xE0100:
                    active.add("ivs")
            if len(k) == 1 and cp in changed:
                active.add("default")
            if k in primary and not aux:
                active.add("admin")
    if aux:
        active.add("secondary")
    if a >= 0:
        active.add("gj")
    if (o >> 16) == 6:
        active.add("additional")
    if o in restored:
        active.add("replaced")
    if method in ("region-SC", "region-TC", "region-HK") or any(
        f" {t} cid" in src for t in ("SC", "TC", "HK")
    ):
        active.add("chinese")
    if sources.reassembled(method, src):
        active.add("parts")
    if method in {"manual", "name", "detail"}:
        active.add("individual")
    if method.startswith("extra-") or (o >> 16) == 6:
        active.add("added")
    if method in ("hentaigana", "kana-mark"):
        active.add("hentaigana")
    if "[1.001]" in src:
        active.add("legacy")
    return sum(FLAGS[x] for x in active)


def index(books, entries, folder, inventory, path, ipa, admin, ivd):
    primary, labels, restored = registry(inventory, books)
    sources_by_slot = origins(folder, books)
    changed = default_differences(books)
    with TTFont(ipa, lazy=True) as ip, TTFont(admin, lazy=True) as ac:
        figures, _, _ = plates.reference(ip, ac)
        by_id = ip.getReverseGlyphMap()
    assigned = read_ivs(ivd)
    for line in ivd.read_text(encoding="utf8").splitlines():
        raw = line.partition("#")[0].strip()
        if raw:
            seq, _coll, id_ = map(str.strip, raw.split(";"))
            code = tuple(int(x, 16) for x in seq.split())
            if code not in assigned and code in books["km"].codes:
                assigned[code] = id_
    seen = set()
    direct = {b.slot(gid) for b in books.values() for gid in b.codes.values()}
    matches = {
        slots[0] for key, tag, aux, slots in entries if slots[2] >= 0 and not aux
    }
    rows = []
    widths = default_widths(books, entries)
    admin_index = {}
    differences = []
    stats = Counter()
    for k, tag, aux, slots in entries:
        i, kg, ofl, a = slots
        method, src = sources_by_slot.get(ofl, ("", ""))
        f = flags(k, tag, aux, slots, method, src, changed, primary, restored)
        if any(x >= 0 and x not in direct for x in slots[:3]):
            f |= FLAGS["unencoded"]
        if i >= 0 and i not in matches:
            f |= FLAGS["unmatched"]
        if not tag and k in primary and not aux:
            admin_index[primary[k]] = len(rows)
        label = labels.get(ofl, "") or (assigned.get(k, "") if not tag else "")
        # A known MJ reference can have a different base default. Store it
        # separately, without filling an unencoded or otherwise absent cell.
        same = -1
        if not tag and not aux and k in figures and a < 0 and k in books["om"].codes:
            same = by_id[figures[k]]
            if same == i:
                same = -1
        if f & FLAGS["default"]:
            check(i >= 0 and same >= 0, "Unexpected default")
            differences.append(
                [
                    sequence(k),
                    books["ipa"].names[i],
                    i,
                    books["ipa"].names[same],
                    same,
                    kg & 65535,
                    ofl & 65535,
                ]
            )
        seen.update(t for t in slots if t >= 0)
        if k and not tag and not aux:
            stats["variation" if len(k) == 2 else "scalar"] += 1
            if all(x >= 0 for x in slots[:3]):
                stats["shared"] += 1
        row = [" ".join(f"{c:04X}" for c in k), tag, i, kg, ofl, f, label]
        if same >= 0 or a >= 0:
            row.extend([a, same])
        if not aux and tag == "fwid" and i in widths and widths[i][0] == k:
            check(
                ofl < 0 and f & FLAGS["unmatched"],
                "Counted a default as a substitution",
            )
            row[5] |= FLAGS["full_em"]
            row.extend([-1] * (9 - len(row)))
            row.append(widths[i][1])
        rows.append(row)
    check(len(admin_index) == 68549, "Missing ID rows")
    for key, book in books.items():
        if key != "ac":
            check(
                all(book.slot(i) in seen for i in range(len(book.names))),
                f"Missing glyphs in {key}",
            )
    with (path / "IPAmj-defaults.tsv").open("w", encoding="utf8", newline="") as fp:
        w = csv.writer(fp, delimiter="\t", lineterminator="\n")
        w.writerow(
            [
                "code",
                "IPA_default",
                "IPA_gid",
                "Bunsen_default",
                "IPA_alternate_gid",
                "KAGE_MJ_gid",
                "OFL_MJ_gid",
            ]
        )
        w.writerows(differences)
    check(len(differences) == 122, "Expected different Japanese defaults")
    emit(path / "rows.js", "MinchoRows", rows)
    emit(
        path / "names.js",
        "MinchoNames",
        {"ipa": books["ipa"].names, "admin": admin_index},
    )
    emit(path / "origins.js", "MinchoOrigins", sources_by_slot)
    return {"entries": len(rows), "registry": len(admin_index), **stats}


def create(faces, folder, inventory, dest, meta, ivd):
    books = {k: Inventory.read(k, *cfg[:2]) for k, cfg in faces.items()}
    # EX is an independent KAGE-only repertoire, outside the three-way
    # comparison. Its GID index never supplies a missing comparison cell.
    extra = books.pop("kx")
    labels = read_ivs(ivd)
    ex = []
    for key, tag, _, slots in aligned({"kx": extra}):
        gid = slots[1] & 65535
        ex.append([" ".join(f"{c:04X}" for c in key), tag, gid, labels.get(key, "")])
    check({r[2] for r in ex} == set(range(len(extra.names))), "Missing EX glyphs")
    emit(dest / "extra.js", "MinchoExtra", {"font": meta.pop("kx"), "rows": ex})
    entries = list(alternatives(books, aligned(books)))
    summary = gap(books, entries, dest)
    stats = index(
        books, entries, folder, inventory, dest, faces["ipa"][0], faces["ac"][0], ivd
    )
    stats.update(glyphs={k: len(b.names) for k, b in books.items()}, ipamj=summary)
    qa = json.loads((folder / "QA.json").read_text(encoding="utf8"))
    document = {
        "version": qa["version"],
        "proof": qa["sha256"],
        "ref": sha(inventory),
        "summary": stats,
        "separate": {"KAGE EX": {"entries": len(ex), "glyphs": len(extra.names)}},
    }
    (dest / "summary.json").write_text(
        json.dumps(document, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf8",
    )
    emit(
        dest / "catalog.js",
        "MinchoCatalog",
        {**document, "faces": FACES, "flags": FLAGS, "fonts": meta},
    )
    print(json.dumps(stats, ensure_ascii=False)[:480], flush=True)
