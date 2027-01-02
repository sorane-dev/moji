"""Coverage of native IPAmj glyphs. Keep inputs, GSUB paths and GIDs separate."""

from __future__ import annotations

import csv
from collections import Counter, defaultdict

from noto_parts import check

from ...repertoire import aliases, sequence
from .inputs import address, priority


def alternatives(books, aligned):
    """Resolve a nested GSUB via a different spelling of the same input.

    For instance U+31F7 U+309A is a ccmp result in both fonts. It also
    has a compatibility private-use alias in the Bunsen MJ face, so a
    one-step vert name alone would miss its vertical counterpart.
    """
    lookup = {}
    for face in ("km", "kg", "kx", "om", "og", "on"):
        if face in books:
            entries = defaultdict(list)
            for tag, inputs, output in books[face].raw:
                entries[tag, inputs].append(output)
            lookup[face] = entries
    for key, tag, variant, slots in aligned:
        if key and "+" in tag and slots[0] >= 0:
            for col, names in ((1, ("km", "kg", "kx")), (2, ("om", "og", "on"))):
                if slots[col] >= 0:
                    continue
                first, *rest = tag.split("+")
                for face in names:
                    if face not in lookup:
                        continue
                    choices = books[face].features.get((key, first), ())
                    for step in rest:
                        choices = [
                            out
                            for i in choices
                            for out in lookup[face].get((step, (i,)), ())
                        ]
                    if len(set(choices)) == 1:
                        slots[col] = books[face].slot(choices[0])
                        break
        yield key, tag, variant, slots


def default_differences(books):
    """Where the scalar alone and its variation selectors group differently."""
    ipa, ofl = (books[k].codes for k in ("ipa", "om"))
    check(ipa.keys() <= ofl.keys(), "Missing IPAmj input")
    changed = set()
    for k in ipa:
        if len(k) == 2:
            base = k[:1]
            if (ipa[k] == ipa[base]) != (ofl[k] == ofl[base]):
                changed.add(base[0])
    check(len(changed) == 122, "Unexpected number of changed defaults")
    return changed


def default_widths(books, entries):
    """Find missing fwid paths whose exact scalar is already a full em.

    Only count an IPAmj slot once. Never treat this as the same GSUB rule or
    as evidence of identical outlines. Do not assume a nalt alias or another
    symbol with the same apparent shape has the desired advance.
    """
    ip, om = books["ipa"], books["om"]
    matches = {slots[0] for _, _, alt, slots in entries if not alt and slots[2] >= 0}
    widths = {}
    for key, tag, alt, (gid, _, _, _) in entries:
        if (
            not alt
            and tag == "fwid"
            and len(key) == 1
            and gid not in matches
            and gid in ip.full_em
            and om.codes.get(key) in om.full_em
        ):
            widths.setdefault(gid, (key, om.slot(om.codes[key])))
    return widths


def gap(books, entries, dest):
    """Report each GID once. Matching an input does not imply identical outlines."""
    ip = books["ipa"]
    encoded = aliases(ip.codes)
    selections = defaultdict(list)
    for codes, tag, variant, slots in entries:
        if slots[0] >= 0 and not variant:
            selections[slots[0]].append((codes, tag, slots[1], slots[2]))
    check(set(selections) == set(range(len(ip.names))), "IPAmj inventory incomplete")
    widths = default_widths(books, entries)
    counts = Counter()
    missing = Counter()
    features = defaultdict(Counter)
    changed = default_differences(books)
    with (dest / "IPAmj-glyphs.tsv").open("w", newline="", encoding="utf8") as fp:
        writer = csv.writer(fp, delimiter="\t", lineterminator="\n")
        writer.writerow(
            [
                "IPA_gid",
                "IPA_name",
                "class",
                "input",
                "feature",
                "IPA_aliases",
                "IPA_output_features",
                "KAGE",
                "OFL",
                "status",
                "changed_default",
                "OFL_default_full_em",
            ]
        )
        for gid, name in enumerate(ip.names):
            paths = selections[gid]
            for key, tag, km, om in paths:
                if tag not in ("", "gid"):
                    group = features[tag.split("+")[-1].split(".")[0]]
                    group["IPA"] += 1
                    group["KAGE"] += km >= 0
                    group["OFL"] += om >= 0
            keys = encoded.get(gid, [])
            tags = sorted(ip.outputs.get(gid, ()))
            role = "cmap" if keys else "GSUB" if tags else "internal"
            option = min(
                paths,
                key=lambda r: (
                    r[3] < 0,
                    gid in widths and (r[0], r[1]) != (widths[gid][0], "fwid"),
                    bool(r[1]),
                    r[2] < 0,
                    len(r[1]),
                    priority(r[0]) if r[0] else (),
                ),
            )
            codes, tag, km, om = option
            status = (
                "input"
                if om >= 0 and not tag
                else "feature"
                if om >= 0
                else "unencoded"
                if not tags
                else "no_source"
                if not codes
                else "default_full_em"
                if gid in widths
                else "no_feature"
            )
            counts[role] += 1
            counts[status] += 1
            if om < 0:
                missing[status + ("/" + ",".join(tags) if tags else "")] += 1
            writer.writerow(
                [
                    gid,
                    name,
                    role,
                    sequence(codes),
                    tag if tag != "gid" else "",
                    " | ".join(map(sequence, keys)),
                    ",".join(tags),
                    address(km),
                    address(om),
                    status,
                    " | ".join(
                        sequence(k) for k in keys if len(k) == 1 and k[0] in changed
                    ),
                    address(widths[gid][1]) if gid in widths else "",
                ]
            )
    with (dest / "IPAmj-inputs.tsv").open("w", newline="", encoding="utf8") as fp:
        w = csv.writer(fp, delimiter="\t", lineterminator="\n")
        w.writerow(
            [
                "sequence",
                "feature",
                "IPA_gid",
                "IPA_name",
                "KAGE",
                "OFL",
                "changed_default",
            ]
        )
        for codes, tag, v, (ipa, k, o, _) in entries:
            if ipa >= 0 and codes and v == 0:
                w.writerow(
                    [
                        sequence(codes),
                        tag,
                        ipa,
                        ip.names[ipa],
                        address(k),
                        address(o),
                        int(not tag and len(codes) == 1 and codes[0] in changed),
                    ]
                )
    check(counts["cmap"] == counts["input"] == 60791, "Unexpected IPAmj mappings")
    check(
        counts["internal"] == 36 and counts["GSUB"] == 533,
        "Unexpected IPAmj glyph count",
    )
    check(
        counts["input"] + counts["feature"] + sum(missing.values()) == 61360,
        "Inconsistent IPAmj coverage",
    )
    return {
        "scalars": sum(len(k) == 1 for k in ip.codes),
        "variations": sum(len(k) == 2 for k in ip.codes),
        "changed_defaults": len(changed),
        "encoded_glyphs": counts["cmap"],
        "substitutions": counts["GSUB"],
        "internal_glyphs": counts["internal"],
        "all_glyphs": len(ip.names),
        "same_input": counts["input"],
        "same_feature": counts["feature"],
        "default_full_em": len(widths),
        "unmatched": dict(sorted(missing.items())),
        "feature_paths": dict(sorted(features.items())),
    }
