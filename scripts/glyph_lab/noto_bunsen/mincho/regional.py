"""Select verified CIDs in two releases of Noto Serif CJK Regular.

A regional face refers to a different cmap into the *same* CFF table.
Keep the human-readable Unicode label, source cmap and exact CID in the
manifest so that a future update cannot silently substitute another form.
"""

from __future__ import annotations

import csv
from contextlib import contextmanager
from itertools import groupby
from operator import itemgetter

from fontTools.ttLib import TTFont
from noto_parts import check, rings, sha, unicode_map

from ..donors import MAX_COMPONENTS, cut, join
from ..static import assembled, to_tt
from . import (
    aboard,
    altars,
    alternates,
    archery,
    arches,
    armed_forms,
    azure,
    banquets,
    beams,
    beasts,
    bends,
    bent_mouths,
    blades,
    blood,
    blossoms,
    boars,
    boats,
    bodies,
    bonfires,
    borders,
    both_sides,
    bow_forms,
    bows,
    bowstrings,
    canes,
    canopies,
    cattle,
    cauldron_forms,
    cauldrons,
    cavities,
    chambers,
    chive_forms,
    chive_parts,
    chive_stack,
    chives,
    clapping,
    claws,
    cliffs,
    cloaks,
    close_pairs,
    closed_turns,
    clouds,
    columns,
    combs,
    corners,
    court_cross,
    covered_walk,
    crafts,
    crooks,
    crossed_hands,
    crosses,
    curves,
    days,
    dense_letters,
    details,
    diagonals,
    dining,
    doors,
    dotted_sides,
    dragons,
    drizzle,
    early_b,
    ears,
    earth,
    effort,
    embankments,
    empty_forms,
    enclosed_walk,
    enclosures,
    estuaries,
    extension_a,
    extension_a_tail,
    eyes,
    fanning,
    farms,
    feathered_birds,
    feathering,
    felt,
    fields,
    figure_proofs,
    figures,
    filaments,
    fins,
    first_strokes,
    flowers,
    flutes,
    footsteps,
    forepart,
    forests,
    frog_forms,
    fronds,
    further_steps,
    gales,
    gardens,
    garments,
    gateways,
    ghosts,
    granaries,
    grass_bars,
    grasslands,
    groves,
    gusts,
    halberds,
    hands,
    harmony,
    harvest,
    hearts,
    heights,
    hemp,
    hems,
    herb_heads,
    herbs,
    herbs_inside,
    herons,
    hides,
    hollows,
    horns,
    horses,
    initial_lines,
    inner_bars,
    inner_edges,
    inner_walk,
    insects,
    inside_frames,
    inside_strokes,
    intercept,
    inverted,
    jade,
    joined_walk,
    journeys,
    jugs,
    junctions,
    knives,
    knots,
    learning,
    leather,
    leaves,
    left_months,
    liao_forms,
    linens,
    lintels,
    lips,
    loose_turns,
    lower_feathers,
    lunar,
    mansions,
    meals,
    mesh,
    metals,
    mice,
    moon_caps,
    moonlight,
    more_tiles,
    mortars,
    moths,
    mountain_posts,
    mouths,
    movement,
    moving_forms,
    names,
    narrow_tiles,
    nets,
    old_silk,
    other_steps,
    outstretched,
    paces,
    paddies,
    pair_strokes,
    paired_dots,
    paired_months,
    paired_silks,
    palms,
    partners,
    passages,
    peaks,
    pennants,
    pinnacles,
    pits,
    platters,
    polearms,
    portage,
    portions,
    post_lengths,
    pottery,
    prods,
    pulses,
    quills,
    radical_forms,
    radicals,
    rails,
    rainbirds,
    ranks,
    rapids,
    rations,
    reed,
    registered_forms,
    relics,
    reservoirs,
    retainers,
    rice_bows,
    rivers,
    rivulets,
    robe,
    roofs,
    roots,
    rowers,
    runners,
    sailing,
    salt,
    sayings,
    schools,
    seafarers,
    secondary_heads,
    shells,
    shimesu,
    shipmates,
    short_posts,
    short_sweeps,
    shuttles,
    sickness,
    side_forms,
    side_wings,
    sight,
    silk,
    silk_forms,
    skeins,
    slant_caps,
    slant_mouth,
    slopes,
    soils,
    sparrows,
    spears,
    speech,
    split_days,
    spools,
    sprouts,
    squares,
    staffs,
    stems,
    storms,
    streams,
    stretched_steps,
    strides,
    stroke_ends,
    summer,
    sunshine,
    tablets,
    teeth,
    testimony,
    thickets,
    threads,
    tides,
    tiers,
    tigers,
    tile_pairs,
    tiles,
    torches,
    tortoises,
    towns,
    tracks,
    trails,
    turns,
    turtle_forms,
    twin_boats,
    twin_posts,
    twin_windows,
    under_eaves,
    underwing,
    upright_trees,
    utterances,
    vats,
    vessels,
    views,
    village,
    vines,
    wagons,
    walking,
    watchers,
    waterforms,
    waterfowl,
    weeks,
    wharves,
    wing_ends,
    wing_variants,
    woven_nets,
    yawns,
    yu,
)
from .variants import remap, spacing

REGIONS = ("JP", "KR", "SC", "TC", "HK")


CURRENT = "2.003"
EARLIER = "1.001"
EARLIER_FILE = "NotoSerifCJK-1.001-Regular.ttc"
EARLIER_SHA = "fca4e00f179520aca910b246b70d6c9d388e219048281e5e5221860b42c93dab"
EARLIER_MARK = " [1.001]"


def previous(folder):
    path = folder / EARLIER_FILE
    check(sha(path) == EARLIER_SHA, "Unexpected Noto Serif CJK 1.001")
    return TTFont(path, fontNumber=0, lazy=True)


def mappings(noto, path, regions=REGIONS):
    result = {"JP": noto.getBestCmap()}
    table = noto.reader.tables["CFF "]
    for index, code in enumerate(regions[1:], 1):
        with TTFont(path, fontNumber=index, lazy=True) as face:
            check(
                face["name"].getDebugName(1) == "Noto Serif CJK " + code,
                f"Unexpected Noto region {code}",
            )
            shared = face.reader.tables["CFF "]
            check(
                shared.offset == table.offset and shared.length == table.length,
                "Regional fonts must share CFF outlines",
            )
            result[code] = face.getBestCmap()
    # A Japanese variation selector is also a valid source of a component.
    # Keep the selector separate from the destination IVS. They often differ.
    for key, cid in unicode_map(noto).items():
        if len(key) == 2:
            result.setdefault(f"{key[1]:X}", {})[key[0]] = cid
    return result


def resolve(maps, c, code, cid):
    check(
        code in maps and maps[code].get(ord(c)) == cid,
        f"Wrong {code} donor for {c} ({cid})",
    )
    return cid


def transform(axis, knots):
    if axis != "xy":
        return spacing(axis, knots)
    horizontal, vertical = knots.split("/")
    x_move, y_move = spacing("x", horizontal), spacing("y", vertical)
    return lambda x, y: (x_move(x, y)[0], y_move(x, y)[1])


def recipes(rows):
    """Keep component order explicit and independent of the output GID order."""
    seen = set()
    for key, stream in groupby(rows, key=itemgetter("keys")):
        parts = list(stream)
        check(key not in seen, "Nonconsecutive component rows")
        seen.add(key)
        check(
            2 <= len(parts) <= MAX_COMPONENTS
            and all(int(r["slot"]) == i for i, r in enumerate(parts, 1))
            and len({(r["dx"], r["dy"]) for r in parts}) == 1,
            f"Invalid components for {key}",
        )
        yield key, parts


def piece(row, catalog):
    maps, glyphs = catalog[row["version"]]
    c, code = row["donor"], row["region"]
    cid = resolve(maps, c, code, row["cid"])
    contours = rings(glyphs[cid])
    x, y = int(row["x"]), int(row["y"])
    indices = row["rings"]
    label = f"{c} {code} {cid}"
    if row["version"] == EARLIER:
        label += EARLIER_MARK
    if (row["keys"], row["donor"]) in herb_heads.EDITS:
        contours = herb_heads.revise(row, contours)
        label += " / " + herb_heads.change(row)
    if short_sweeps.PART.get(row["keys"]) == cid:
        contours = short_sweeps.adjust(row, contours)
        label += " / " + short_sweeps.DESCRIPTION
    adjustment = details.frame_adjustment(row)
    if adjustment:
        contours = list(contours)
        contours[7] = details.double_bar(contours)
        label += " / " + adjustment
    adjustment = details.post_adjustment(row)
    if adjustment:
        contours = list(contours)
        contours[4] = details.upper_posts(contours)
        label += " / " + adjustment
    if indices == "*":
        check(row["axis"] != "-", "Unfitted whole ideograph")
        ops = [op for path in contours for op in path]
    else:
        check(max(abs(x), abs(y)) <= 140, "Excessive component shift")
        ids = tuple(map(int, indices.split(",")))
        ops = cut(contours, ids, x, y)
        label += f" [{indices}]"
    if row["axis"] == "-":
        check(row["knots"] == "-", "Unassigned spacing map")
        return f"{label} ({x},{y})", ops
    check(x == y == 0, "Fitted contour already includes its placement")
    return label + " / fit " + row["axis"], remap(
        ops, transform(row["axis"], row["knots"])
    )


@contextmanager
def catalog(noto, path):
    # The same CID in a different release can point to an unrelated character.
    # Always verify the version, regional input, CID and shared CFF together.
    with previous(path.parent) as earlier:
        yield {
            CURRENT: (mappings(noto, path), noto.getGlyphSet()),
            EARLIER: (
                mappings(earlier, path.parent / EARLIER_FILE, REGIONS[:4]),
                earlier.getGlyphSet(),
            ),
        }


# Each of these generators takes a lookup into the immutable Japanese CFF.
# Keep one list for the release and for a proof of a single drawing family.
SERIES = (
    alternates.draw,
    figure_proofs.draw,
    garments.draw,
    shimesu.draw,
    yu.draw,
    herb_heads.draw,
    lintels.draw,
    old_silk.draw,
    herbs_inside.draw,
    inside_strokes.draw,
    cavities.draw,
    turns.draw,
    silk_forms.draw,
    paired_dots.draw,
    dotted_sides.draw,
    fanning.draw,
    radical_forms.draw,
    stroke_ends.draw,
    side_forms.draw,
    empty_forms.draw,
    bent_mouths.draw,
    narrow_tiles.draw,
    pottery.draw,
    inside_frames.draw,
    inner_bars.draw,
    tile_pairs.draw,
    more_tiles.draw,
    moon_caps.draw,
    dense_letters.draw,
    grass_bars.draw,
    diagonals.draw,
    testimony.draw,
    utterances.draw,
    secondary_heads.draw,
    twin_windows.draw,
    inner_walk.draw,
    enclosed_walk.draw,
    covered_walk.draw,
    ranks.draw,
    joined_walk.draw,
    slant_caps.draw,
    slant_mouth.draw,
    armed_forms.draw,
    mountain_posts.draw,
    post_lengths.draw,
    stretched_steps.draw,
    further_steps.draw,
    other_steps.draw,
    court_cross.draw,
    paired_silks.draw,
    village.draw,
    thickets.draw,
    close_pairs.draw,
    upright_trees.draw,
    portions.draw,
    dining.draw,
    rations.draw,
    weeks.draw,
    peaks.draw,
    watchers.draw,
    herons.draw,
    both_sides.draw,
    underwing.draw,
    intercept.draw,
    sparrows.draw,
    rainbirds.draw,
    feathering.draw,
    reed.draw,
    turtle_forms.draw,
    robe.draw,
    woven_nets.draw,
    borders.draw,
    inner_edges.draw,
    harmony.draw,
    twin_posts.draw,
    short_posts.draw,
    cauldron_forms.draw,
    rice_bows.draw,
    frog_forms.draw,
    bow_forms.draw,
    closed_turns.draw,
    moving_forms.draw,
    loose_turns.draw,
    retainers.draw,
    paces.draw,
    pair_strokes.draw,
    paired_months.draw,
    left_months.draw,
    split_days.draw,
    lower_feathers.draw,
    learning.draw,
    feathered_birds.draw,
    side_wings.draw,
    liao_forms.draw,
    wing_variants.draw,
    wing_ends.draw,
    sailing.draw,
    aboard.draw,
    portage.draw,
    shipmates.draw,
    rowers.draw,
    seafarers.draw,
    wharves.draw,
    twin_boats.draw,
    azure.draw,
    forepart.draw,
    chives.draw,
    chive_forms.draw,
    chive_parts.draw,
    chive_stack.draw,
    registered_forms.draw,
    radicals.draw,
    enclosures.draw,
    earth.draw,
    roofs.draw,
    bows.draw,
    hearts.draw,
    hands.draw,
    days.draw,
    waterforms.draw,
    rivers.draw,
    fields.draw,
    eyes.draw,
    threads.draw,
    ears.draw,
    herbs.draw,
    insects.draw,
    speech.draw,
    movement.draw,
    vessels.draw,
    meals.draw,
    dragons.draw,
    extension_a.draw,
    extension_a_tail.draw,
    early_b.draw,
    columns.draw,
    curves.draw,
    slopes.draw,
    drizzle.draw,
    paddies.draw,
    nets.draw,
    cloaks.draw,
    journeys.draw,
    gusts.draw,
    beasts.draw,
    first_strokes.draw,
    archery.draw,
    halberds.draw,
    grasslands.draw,
    reservoirs.draw,
    initial_lines.draw,
    bends.draw,
    inverted.draw,
    figures.draw,
    passages.draw,
    roots.draw,
    squares.draw,
    pits.draw,
    effort.draw,
    rails.draw,
    crosses.draw,
    cliffs.draw,
    crossed_hands.draw,
    mouths.draw,
    lips.draw,
    arches.draw,
    corners.draw,
    soils.draw,
    embankments.draw,
    summer.draw,
    outstretched.draw,
    partners.draw,
    canopies.draw,
    chambers.draw,
    footsteps.draw,
    under_eaves.draw,
    sprouts.draw,
    rivulets.draw,
    linens.draw,
    filaments.draw,
    mansions.draw,
    bowstrings.draw,
    combs.draw,
    strides.draw,
    pulses.draw,
    polearms.draw,
    blades.draw,
    palms.draw,
    clapping.draw,
    prods.draw,
    pennants.draw,
    sunshine.draw,
    moonlight.draw,
    forests.draw,
    groves.draw,
    yawns.draw,
    relics.draw,
    felt.draw,
    streams.draw,
    tides.draw,
    estuaries.draw,
    torches.draw,
    bonfires.draw,
    claws.draw,
    cattle.draw,
    jade.draw,
    tiles.draw,
    farms.draw,
    sickness.draw,
    hides.draw,
    platters.draw,
    sight.draw,
    spears.draw,
    altars.draw,
    harvest.draw,
    hollows.draw,
    canes.draw,
    granaries.draw,
    silk.draw,
    skeins.draw,
    mesh.draw,
    quills.draw,
    lunar.draw,
    bodies.draw,
    mortars.draw,
    boats.draw,
    leaves.draw,
    flowers.draw,
    vines.draw,
    blossoms.draw,
    tigers.draw,
    moths.draw,
    blood.draw,
    hems.draw,
    views.draw,
    horns.draw,
    sayings.draw,
    boars.draw,
    shells.draw,
    runners.draw,
    tracks.draw,
    wagons.draw,
    trails.draw,
    walking.draw,
    towns.draw,
    jugs.draw,
    metals.draw,
    gateways.draw,
    doors.draw,
    pinnacles.draw,
    clouds.draw,
    leather.draw,
    gales.draw,
    storms.draw,
    banquets.draw,
    horses.draw,
    heights.draw,
    cauldrons.draw,
    ghosts.draw,
    fins.draw,
    waterfowl.draw,
    salt.draw,
    hemp.draw,
    mice.draw,
    teeth.draw,
    flutes.draw,
    gardens.draw,
    crafts.draw,
    tablets.draw,
    knots.draw,
    knives.draw,
    crooks.draw,
    schools.draw,
    staffs.draw,
    beams.draw,
    rapids.draw,
    tiers.draw,
    spools.draw,
    fronds.draw,
    shuttles.draw,
    vats.draw,
    tortoises.draw,
)


def drawings(noto, catalog, only=None):
    """Yield (module, kind, key, description, outline) from named generators."""
    original = alternates.donor(noto)
    for draw in (names.draw, details.draw, junctions.draw, *SERIES):
        module = draw.__module__.rsplit(".", 1)[-1]
        if only is not None and module not in only:
            continue
        kind = "name" if draw is names.draw else "detail"
        if draw is junctions.draw:
            stream = draw(noto, catalog[EARLIER])
        elif draw in (names.draw, details.draw):
            stream = draw(noto)
        else:
            stream = draw(original)
        for key, label, glyph in stream:
            yield module, kind, key, label, glyph


def collect(stream, index):
    """Record the generator for fast lookup, without relying on an output GID."""
    forms = {}
    for module, kind, key, label, glyph in stream:
        check((kind, key) not in forms, "Duplicate custom variant")
        index[kind, key] = module
        forms[kind, key] = label, glyph
    return forms


def write_index(path, index):
    with path.open("w", encoding="utf8", newline="") as fp:
        table = csv.writer(fp, delimiter="\t", lineterminator="\n")
        table.writerow(["region", "source", "module"])
        for (kind, src), module in sorted(index.items()):
            table.writerow([kind, "+".join(f"{cp:X}" for cp in src), module])


def assignments(catalog, direct, compositions, forms, *, partial=False):
    for dest, source, row in direct:
        code, cid = row["region"], row["cid"]
        maps, glyphs = catalog[row["version"]]
        dx, dy = int(row["dx"]), int(row["dy"])
        check(dx * dx + dy * dy <= 103**2, "Extreme optical placement")
        if code in {"name", "detail"}:
            check(
                row["version"] == CURRENT
                and source in dest
                and (code, source) in forms
                and cid == "-",
                "Invalid custom variant",
            )
            label, g = forms.pop((code, source))
            method = code
        else:
            check(
                len(source) == 1 and any(s[0] == source[0] for s in dest), "Wrong base"
            )
            resolve(maps, chr(source[0]), code, cid)
            method = "region-" + code if code in REGIONS else "noto-alt"
            label, g = cid, to_tt(glyphs[cid].draw)
            if row["version"] == EARLIER:
                label += EARLIER_MARK
            if row["keys"] in short_sweeps.DIRECT:
                check(
                    cid == short_sweeps.DIRECT[row["keys"]], "Changed regional source"
                )
                label = f"{chr(source[0])} {code} {label} / {short_sweeps.DESCRIPTION}"
                method = "detail"
                g = assembled(short_sweeps.adjust(row, rings(glyphs[cid])))
        yield dest, method, label, g, (dx, dy)
    check(not forms, "Missing a custom variant")
    changes = stems.ADJUSTMENTS.copy()
    for dest, parts in compositions:
        # Some replacements preserve an untouched part of the original
        # scalar (e.g. the right side of 䙇). Read it only from the immutable
        # source, never from this plan. Require a genuine contour subset,
        # a different second donor and no transform of the retained side.
        for row in parts:
            if any(k[0] == ord(row["donor"]) for k in dest):
                check(row["rings"] != "*", "Expected a partial base donor")
                if not any(len(k) == 2 for k in dest):
                    maps, glyphs = catalog[row["version"]]
                    cid = resolve(maps, row["donor"], row["region"], row["cid"])
                    check(
                        len(parts) == 2
                        and len({p["donor"] for p in parts}) == 2
                        and row["axis"] == "-"
                        and int(row["x"]) == int(row["y"]) == 0
                        and int(row["dx"]) == int(row["dy"]) == 0
                        and len(row["rings"].split(",")) < len(rings(glyphs[cid])),
                        "Expected an unchanged part of the original base",
                    )
        dx, dy = int(parts[0]["dx"]), int(parts[0]["dy"])
        check(dx * dx + dy * dy <= 103**2, "Excessive optical shift")
        labels, segments = zip(*(piece(r, catalog) for r in parts), strict=True)
        method = "parts-006"
        if len(parts) == 6:
            method = "parts-six-006"
        elif len(parts) == 5:
            method = "parts-five-006"
        elif len(parts) == 4:
            method = "parts-quad-006"
        elif len(parts) == 3:
            method = "parts-triple-006"
        elif any(r["axis"] != "-" for r in parts):
            method = "parts-fit-006"
        label = " + ".join(labels)
        edit = changes.pop(parts[0]["keys"], None)
        if edit:
            glyph = stems.connect(parts, segments, edit)
            yield dest, method, label + " / 筆画調整", glyph, (dx, dy)
            continue
        adjustment, shapes = details.connect_stems(parts, segments)
        if adjustment:
            # Verify the original, independent pieces as well as the
            # connected outlines. No implicit overlap or union is allowed.
            join(segments)
            label += " / " + adjustment
        yield dest, method, label, join(shapes), (dx, dy)
    if not partial:
        check(not changes, "Unused stroke corrections")
