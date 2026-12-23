"""Produce a private preview from individual ink images, with no font reference.

Every input is assigned a temporary supplementary PUA character in file order.
The generated font is for inspection, not a replacement catalogue.
"""

import argparse
from pathlib import Path

import numpy as np
from bundle import load
from contours import FONT_ARGS
from detail_eval import calibrate, from_masks
from editions import DIRECT as NATIVE_EDITION
from editions import DISPLAY, FOLDERS, PRINT
from editions import WEB as WEB_EDITION
from metrics import save_json
from outline import compile_otf, roundtrip
from PIL import Image
from prepare import digest
from projection import project
from quality import SIZES, metrics
from raster_proxy import area
from restore import FORMATS


def read_png(path, side):
    with Image.open(path) as img:
        if (
            img.format != "PNG"
            or img.size != (side, side)
            or getattr(img, "n_frames", 1) != 1
        ):
            raise ValueError(f"expected one {side}x{side} PNG at {path}")
        rgba = img.convert("RGBA")
        paper = Image.new("RGBA", rgba.size, "white")
        paper.alpha_composite(rgba)
        ink = 255 - np.asarray(paper.convert("L"), dtype=np.uint8)
    if ink.min() >= 128 or ink.max() < 128:
        raise ValueError(f"need dark ink on light paper at {path}")
    return ink


VIRTUAL={"virtual1":"mean","protected1":"robust","cautious1":"reserve"}
PANEL_REQUESTS=("ask-panels","ask-cost")
PRECISE_SINGLE = {
    **{k:"mj" for k in VIRTUAL},
    "kanji1": "mj",
    "rescan1": "mj",
    "micro1": "mj",
    "peer1": "mj",
    "cff1": "noto",
}
SINGLE_FINE = ("fine1", "fusion1", "noto1", "auto1", *PRECISE_SINGLE)
FINE = (*SINGLE_FINE, "fine2", "fine5")
LATTICE = ("lattice13", "signed13", "signed10", *DISPLAY)
FIXED = ("ten", "thirteen", "precise10", "precise13", *LATTICE)
MULTI = ("cross", "pinned", "scale4", "grid4", "collect", *FIXED)
SPARSE = ("adaptive", "grid", "confidence", "cells")
PEER_REQUESTS = (*PANEL_REQUESTS,"ask-peer", "ask-guard", "ask-bridge", "ask-print","ask-clean","ask-edge")
SPARSE_FINE = ("ask512", *PEER_REQUESTS)
DIRECT = (
    *FINE,
    *SPARSE_FINE,
    "trace",
    "repair",
    "phase",
    "voting",
    "scale1",
    "grid1",
    *SPARSE,
    *MULTI,
)
DYNAMIC = (*SPARSE, "collect", *SPARSE_FINE)


def ordered_request(run, files, src, primary=None):
    """Canonicalize even floating-point reduction order before ranking.

    Reorder outputs back to the supplied file order to preserve the user's
    glyph mapping. A lexical tiebreak after inference alone is insufficient
    when repeated glyphs fall on different sides of SIMD block boundaries.
    """
    names = [p.name for p in files]
    if len(names) != len(src) or len(set(names)) != len(names):
        raise ValueError("expected a unique directory for each glyph")
    order = np.argsort(names, kind="stable")
    supplied = (
        None if primary is None else {s: raw[order] for s, raw in primary.items()}
    )
    result = run([files[i] for i in order], src[order], supplied)
    if result is None:
        return None
    batch, codes, measured = result
    inverse = np.argsort(order)
    return (
        {**batch, "paths": [batch["paths"][i] for i in inverse]},
        np.asarray(codes)[inverse],
        [measured[i] for i in inverse],
    )


def acquire_fine(root, files, src, out, count, only, mode="ask512"):
    from adaptive import ranking, ranking_csv
    from fusion_study import (
        QUERY,
        Fusion,
        fit,
        frozen,
        predict,
        readings,
        reconsider,
        schedule,
        seed,
    )

    if mode in PANEL_REQUESTS:
        from panel_input import acquire as panels
        return panels(root,files,src,out,count,only,pixels=mode=="ask-cost")
    names = [file.name for file in files]
    if len(names) != len(set(names)):
        raise ValueError("duplicate glyph directory")
    if mode in PEER_REQUESTS:
        from peer_request import policy, process, revise
        from peer_retry import correct
        from peer_retry import policy as retry_policy

        retry_policy(root)
        if mode in ("ask-guard","ask-bridge","ask-print","ask-clean","ask-edge"):
            if mode in ("ask-bridge","ask-print","ask-clean","ask-edge"):
                from peer_bridge import inputs
            else:
                from peer_guard import inputs

            original, moves, estimates, scores = inputs(root, src)
        else:
            choice, _ = policy(root)
            original, moves, estimates, all_scores = process(root, src)
            scores = all_scores[choice]
    else:
        choice = frozen(root)
        estimates, all_scores = predict(Fusion(root), src)
        scores = all_scores[choice]
    ranks = ranking(scores)
    request = schedule(ranks, count)
    ranking_csv(out / "requests.csv", names, ranks, scores, count, levels=QUERY)
    if only:
        print(out / "requests.csv", count, "observations")
        return None
    supplied = {}
    for s, ids in request.items():
        items = [read_png(files[i] / f"{s}.png", s) for i in ids]
        supplied[s] = np.stack(items) if items else np.empty((0, s, s), np.uint8)
    measured = readings(src, request, supplied)
    if mode in PEER_REQUESTS:
        batch, changed = revise(original, estimates, measured)
        batch, retried, _ = correct(batch, measured)
        changed = sorted(set(changed + retried))
        if mode in ("ask-print","ask-clean","ask-edge"):
            from bridge_print import check
            batch,checked=check(batch)
            changed=sorted(set(changed)|set(checked))
            if mode in ("ask-clean","ask-edge"):
                from geometry_fit import tidy
                batch,fixes=tidy(batch)
                changed=sorted(set(changed)|set(fixes))
                if mode=="ask-edge":
                    from endpoint_fit import smooth
                    batch,adjusted=smooth(batch)
                    changed=sorted(set(changed)|set(adjusted))
    else:
        base = seed(root, src, 2)
        original, moves, _ = fit(base, estimates, [{512: v} for v in src])
        batch, changed = reconsider(base, original, estimates, measured)
    if changed:
        moves[changed] = 300
    return batch, moves, measured


def acquire(root, files, src, out, count, only, primary=None, mode="adaptive"):
    if mode == "spectrum13":
        from spectrum_study import infer

        batch, codes, measurements = acquire(
            root, files, src, out, count, only, primary, "balanced13"
        )
        panels = {s: np.stack([r[s] for r in measurements]) for s in measurements[0]}
        result, codes = infer(root, batch, panels, codes)
        return result, codes, measurements
    if mode in ("sensor13", "font13"):
        from projection_study import infer

        batch, codes, measurements = acquire(
            root, files, src, out, count, only, primary, "balanced13"
        )
        panels = {s: np.stack([r[s] for r in measurements]) for s in measurements[0]}
        result, codes = infer(root, batch, panels, codes, adapt=mode == "font13")
        return result, codes, measurements
    if mode in ("detail13","vertex13"):
        from detail_study import infer
        from native_fit import AUX
        panels=dict(primary)
        for s in AUX:
            panels[s]=np.stack([read_png(f/f"{s}.png",s) for f in files])
        output,codes=infer(root,panels,vertices=mode=="vertex13")
        return output,codes,[{s:x[i] for s,x in panels.items()} for i in range(len(files))]
    if mode in ("solid13","optical13","webcut16"):
        from solid_study import MODES,apply
        batch,_,measurements=acquire(root,files,src,out,count,only,primary,MODES[mode])
        panels={s:np.stack([r[s] for r in measurements]) for s in measurements[0]}
        output,changes=apply(root,mode,batch,panels)
        code=29000 if mode=="optical13" else 28000
        return output,[code if i in changes else 0 for i in range(len(files))],measurements
    if mode in ("sections16","pulse16","tuned16"):
        from browser_audit import SIZES as WEB
        if mode=="sections16":
            from section_suite import infer
            source="knots16"
        elif mode=="tuned16":
            from web_finish import infer,FIRST
            source=FIRST
        else:
            from pulse_study import infer,PARENT
            source=PARENT
        batch,_,measurements=acquire(root,files,src,out,count,only,primary,source)
        panels={s:np.stack([r[s] for r in measurements]) for s in measurements[0]}
        web={s:np.stack([read_png(f/f"chrome-{s}.png",s) for f in files]) for s in WEB}
        result,codes=infer(root,batch,panels,web)
        return result,codes,measurements
    if mode == "knots16":
        from browser_audit import SIZES as WEB
        from knot_fit import choose, seek
        from knot_study import plan

        plan(root)
        batch, _, measurements = acquire(
            root, files, src, out, count, only, primary, "hybrid16"
        )
        panels = {s: np.stack([r[s] for r in measurements]) for s in measurements[0]}
        web = {
            s: np.stack([read_png(f / f"chrome-{s}.png", s) for f in files])
            for s in WEB
        }
        result, _, steps = choose(batch, seek(batch, panels, web))
        return result, [int(25000 + s if s else 0) for s in steps], measurements
    if mode in PRINT:
        from preflight_study import apply

        batch, codes, measurements = acquire(
            root, files, src, out, count, only, primary, PRINT[mode]
        )
        panels = {s: np.stack([r[s] for r in measurements]) for s in measurements[0]}
        web = None
        if mode in WEB_EDITION:
            from browser_audit import SIZES as WEB

            web = {
                s: np.stack([read_png(f / f"chrome-{s}.png", s) for f in files])
                for s in WEB
            }
        calibrated, events = apply(root, mode, batch, panels, web)
        return (
            calibrated,
            [24000 if i in events else v for i, v in enumerate(codes)],
            measurements,
        )
    if mode in NATIVE_EDITION:
        from native_fit import AUX, recover, seed
        from native_study import frozen as native_plan

        option, _ = native_plan(root)
        panels = dict(primary)
        for s in AUX:
            panels[s] = np.stack([read_png(f / f"{s}.png", s) for f in files])
        start = seed(root, panels[512])
        batch, moves = recover(root, start, panels, option)
        if mode in FOLDERS:
            from dense_study import freeze
            from dense_study import recover as sharpen_grid

            recipe, _ = freeze(root)
            batch, moves = sharpen_grid(root, batch, panels, moves, recipe)
        codes = moves["correction"]
        if mode in ("joint13", "balanced13", "screen16", "hybrid16"):
            start_grid = batch
            from anchor_study import frozen as anchor_cut
            from joint_fit import predict, refine
            from joint_study import plan as joint_plan

            logits = predict(root, panels)
            batch, log = refine(
                batch, panels, logits, anchor_cut(root)[0], joint_plan(root)[0]
            )
            codes = [
                int(17000 + t if t else c)
                for t, c in zip(log["steps"], codes, strict=True)
            ]
        if mode in ("balanced13", "hybrid16"):
            original_joint = batch
            from balance_fit import refine as balance
            from balance_study import plan as balance_plan

            batch, log = balance(
                batch, panels, logits, anchor_cut(root)[0], balance_plan(root)[0]
            )
            codes = [
                int(22000 + t if t else c)
                for t, c in zip(log["steps"], codes, strict=True)
            ]
        if mode in WEB_EDITION:
            from browser_audit import SIZES as WEB
            from canvas_study import optimize

            target = {
                s: np.stack([read_png(f / f"chrome-{s}.png", s) for f in files])
                for s in WEB
            }
            if mode in ("screen16", "hybrid16"):
                from canvas_iter import RECIPES, choose, search
                from screen_study import plan as screen_plan

                base = optimize(root, start_grid, panels, target)[0]
                rule, _ = screen_plan(root)
                keys = [list(RECIPES)[i] for i in rule["codes"]]
                states = search(
                    base,
                    original_joint if mode == "hybrid16" else batch,
                    panels,
                    target,
                    keys,
                )
                if mode == "hybrid16":
                    fine_paths = batch
                batch, _, actions, _ = choose(base, states, rule)
                code = 21000
                if mode == "hybrid16":
                    import hybrid_fit
                    from hybrid_study import plan as hybrid_plan

                    cases = hybrid_fit.search(
                        batch, fine_paths, panels, target, logits, anchor_cut(root)[0]
                    )
                    batch, _, actions, _ = hybrid_fit.choose(
                        batch, cases, hybrid_plan(root)[0]
                    )
                    code = 23000
            else:
                batch, _, actions, _ = optimize(root, batch, panels, target)
                code = 19000
            codes = [int(code + x if x else 0) for x in actions]
        if mode in ("series13", "anchor13"):
            if mode == "anchor13":
                from anchor_study import refine_images
            else:
                from continuum_study import refine_images
            batch, codes = refine_images(root, batch, panels, codes)
        measured = [{s: v[i] for s, v in panels.items()} for i in range(len(files))]
        return batch, codes, measured
    if mode in SPARSE:
        from adaptive import ranking_csv, schedule

        if mode == "cells":
            from cell_stack import request
        elif mode == "confidence":
            from confidence import request
        elif mode == "grid":
            from grid_sensors import request
        else:
            from adaptive import request

        ranks, scores, state = request(root, src)
        measured = [{256: image} for image in src]
    else:
        from collect_study import write_order as ranking_csv
        from scale_requests import request, schedule
        from scale_study import project as fit_scales

        incoming, _, prior = fit_scales(root, "scale4", primary)
        measured = [{s: raw[i] for s, raw in primary.items()} for i in range(len(src))]
        if mode == "collect":
            ranks, scores = request(root, src, incoming)
        else:
            from collect_study import BUDGETS, query
            from scale_requests import frozen

            frozen(root)
            levels = BUDGETS[
                "ten" if mode in ("ten", "precise10", "signed10") else "all"
            ]
            requested = query(src, levels)

    names = [path.name for path in files]
    if len(names) != len(set(names)):
        raise ValueError("each glyph directory needs a unique name")
    if mode in DYNAMIC:
        requested = schedule(ranks, count)
        ranking_csv(out / "requests.csv", names, ranks, scores, count)
        if only:
            print(out / "requests.csv", count, "observations")
            return None
    observations = {}
    for s, ids in requested.items():
        tiles = np.empty((len(ids), s, s), np.uint8)
        for i, index in enumerate(ids):
            tiles[i] = read_png(files[index] / f"{s}.png", s)
            measured[index][s] = tiles[i]
        observations[s] = tiles
    if mode in SPARSE:
        from adaptive import complete

        batch, codes = complete(state, requested, observations)
    else:
        from scale_collect import correct

        batch, codes, cost = correct(incoming, primary, requested, observations)
        if mode in ("precise10", "precise13", *LATTICE):
            from precision import retry
            from precision_study import plan

            plan(root)
            batch, events = retry(
                root,
                batch,
                incoming,
                np.flatnonzero(cost),
                lambda i: {s: v[None] for s, v in measured[i].items()},
            )
            for i, decision in events.items():
                if decision not in ("original", "unresolved"):
                    codes[i] = 1000
            if mode in LATTICE:
                import lattice_study
                from display_study import PARENT

                lattice_study.plan(root)
                batch, edits, _ = lattice_study.retry(
                    root,
                    batch,
                    incoming,
                    events,
                    lambda i: {s: v[None] for s, v in measured[i].items()},
                    PARENT.get("display13" if mode == "press13" else mode, mode),
                )
                for i, decision in edits.items():
                    if decision in ("projected", "mixed-winding"):
                        codes[i] = 2000
                if mode in DISPLAY:
                    from display_fit import retry as display_retry
                    from display_study import plan as display_plan

                    display_plan(root)
                    batch, repairs = display_retry(
                        batch,
                        incoming,
                        lambda i: {s: v[None] for s, v in measured[i].items()},
                    )
                    for i, event in repairs.items():
                        if event["kind"] != "unresolved":
                            codes[i] = 4000
                    if mode == "press13":
                        from press_study import plan as press_plan
                        from press_study import repair as press_retry

                        press_plan(root)
                        batch, changes = press_retry(
                            batch,
                            incoming,
                            lambda i: {s: v[None] for s, v in measured[i].items()},
                        )
                        for i, event in changes.items():
                            if event["kind"] != "unresolved":
                                codes[i] = 8000
        codes = (np.asarray(prior) != 0) | (codes != 0)
    return batch, codes, measured


def supplementary_metrics(font, measured):
    """Only rasterize the requested pairs, including sparse high-resolution inputs."""
    import freetype as ft
    from outline import set_origin
    from prepare import render

    face = ft.Face(str(font))
    report = [{} for _ in measured]
    for s in sorted(set().union(*measured) - set(SIZES)):
        set_origin(face, s)
        for i, samples in enumerate(measured):
            if s in samples:
                outside = []
                gid = face.get_char_index(0xF0000 + i)
                mask = render(face, gid, s, outside)
                report[i][str(s)] = {
                    **metrics(samples[s], mask),
                    "overflow": bool(outside),
                }
    return report


def build(
    root, mode, files, out, weight=None, raster=None, requests=None, plan_only=False
):
    if mode not in DYNAMIC and (requests is not None or plan_only):
        raise ValueError("extra requests require one of " + ", ".join(DYNAMIC))
    plan_path = (
        root
        / {
            "trace": "projection",
            "repair": "repair",
            "phase": "phase",
            "voting": "voting",
            "cross": "cross",
            "pinned": "pinned",
            "scale1": "scale1",
            "scale4": "scale4",
            "adaptive": "adaptive",
            "grid": "grid",
            "confidence": "confidence",
            "cells": "cells",
            "grid1": "grid1",
            "grid4": "grid4",
            "collect": "collect",
            "ten": "collect",
            "thirteen": "collect",
            "precise10": "precision",
            "precise13": "precision",
            **{m: "lattice" for m in LATTICE if m not in DISPLAY},
            **{m: "display" for m in DISPLAY},
            "press13": "press",
            "native13": "native",
            "series13": "continuum",
            "anchor13": "anchors",
            **FOLDERS,
            **{m: "large-input" for m in FINE},
            **{k: f"single/{d}" for k, d in PRECISE_SINGLE.items()},
            "fusion1": "fusion",
            "rescan1": "rescan",
            "micro1": "micro",
            "peer1": "peer-image",
            "noto1": "cff",
            "auto1": "cff",
            "ask512": "fusion",
            "ask-peer": "peer-retry",
            "ask-guard": "peer-guard",
            "ask-bridge":"peer-bridge",
            "ask-print":"peer-bridge",
            "ask-clean":"peer-bridge",
            "ask-edge":"peer-bridge",
            **{k:"panels" for k in (*VIRTUAL,*PANEL_REQUESTS)},
            "master": "master",
            "refined": "master/refined",
            "gothic": "style",
            "weight": "weights",
        }[mode]
        / "selection.json"
    )
    if mode=="ask-cost":
        plan_path=plan_path.with_name("cost.json")
    if mode == "grid":
        plan_path = plan_path.with_name("sensors.json")
    if raster:
        if mode not in ("repair", "phase", "scale1"):
            raise ValueError("only restoration accepts a different raster format")
        plan_path = (
            root
            / {
                "phase": f"enhanced/{raster}/selection.json",
                "repair": f"restoration/{raster}/frozen.json",
                "scale1": f"bridge/{raster}/selection.json",
            }[mode]
        )
    plan = load(root, plan_path)
    if mode == "master" and plan["winner"] == "previous":
        return build(root, "weight", files, out, weight=weight)
    if raster:
        from raster_study import expanded_recipe

        if mode == "repair" and expanded_recipe(root, raster) != plan["source"]:
            raise ValueError("changed raster plan")
        side = FORMATS[raster][0]
    elif mode in (*FINE, *SPARSE_FINE):
        side = 512
    elif mode in DIRECT or mode in ("master", "refined"):
        side = 256
    elif mode == "weight":
        if str(weight) not in plan["weights"]:
            raise ValueError("weight unavailable for this family")
        spec = plan["weights"][str(weight)]
        side = spec["side"]
    else:
        spec = plan["methods"][plan["winner"]]["spec"]
        side = spec["side"]
    if not 0 < len(files) < 65535:
        raise ValueError("invalid glyph count")
    if mode in SPARSE_FINE:
        src = np.stack([read_png(p / "512.png", 512) for p in files])
    elif mode in FINE:
        from large_input_fit import MODES

        observed = {
            s: np.stack(
                [
                    read_png(path if mode in SINGLE_FINE else path / f"{s}.png", s)
                    for path in files
                ]
            )
            for s in MODES["fine1" if mode in SINGLE_FINE else mode]
        }
        src = observed[512]
    elif mode in MULTI:
        observed = {
            s: np.stack([read_png(p / f"{s}.png", s) for p in files]) for s in SIZES
        }
        src = observed[256]
    elif mode in SPARSE:
        src = np.stack([read_png(p / "256.png", 256) for p in files])
    else:
        src = np.stack([read_png(p, side) for p in files])
    out.mkdir(parents=True, exist_ok=False)
    font = out / "local-preview.otf"
    cost = risk = correction = measured = grid_scores = None
    if mode in (*FINE, *SPARSE_FINE):
        from cross_size import GRID
        from large_input_fit import project as from_fine
        from large_input_study import frozen as check_fine

        check_fine(root)
        if mode in SPARSE_FINE:
            default={"ask-panels":4,"ask-cost":2016}.get(mode,1)
            count = len(src)*default if requests is None else requests
            trial = ordered_request(
                lambda f, x, _: acquire_fine(root, f, x, out, count, plan_only, mode),
                files,
                src,
            )
            if trial is None:
                return
            batch, correction, measured = trial
        else:
            if mode in ("peer1",*VIRTUAL):
                from rescan_study import project as rescan
                from transfer_net import Peer

                batch, correction, cost, _ = rescan(
                    root,src,reader_class=Peer,label="peer1"
                )
                if mode in VIRTUAL:
                    from virtual_export import infer
                    batch,decisions=infer(root,batch,src,recipe=VIRTUAL[mode])
                    correction=np.where(decisions[:,0],32000+decisions[:,0],correction)
                    cost=None
            elif mode == "micro1":
                from micro_policy import Micro
                from rescan_study import project as rescan

                batch, correction, cost, _ = rescan(
                    root, src, reader_class=Micro, label=mode
                )
            elif mode == "rescan1":
                from rescan_study import project as rescan

                batch, correction, cost, _ = rescan(root, src)
            elif mode in PRECISE_SINGLE:
                from single_precision import project as precise

                batch, correction, cost = precise(root, src, PRECISE_SINGLE[mode])
            elif mode in ("noto1", "auto1"):
                from cff_study import project as adapt

                batch, correction, cost, grid_scores = adapt(
                    root, src, automatic=mode == "auto1"
                )
            elif mode == "fusion1":
                from fusion_study import project as fuse

                batch, correction, cost = fuse(root, src)
            else:
                batch, correction, cost = from_fine(root, mode, observed)
            measured = [{s: a[i] for s, a in observed.items()} for i in range(len(src))]
        expected = src
        if mode in PRECISE_SINGLE or mode in PEER_REQUESTS:
            from single_precision import render

            rendered, nbytes, over = render(
                batch, PRECISE_SINGLE.get(mode, "mj"), out=font
            )
        else:
            rendered, nbytes, over = compile_otf(
                batch,
                (*SIZES, 512),
                font_args=["--upem", str(GRID), "--no-simplify"],
                font_output=font,
            )
    elif raster:
        from raster_study import reconstruct

        expected = src
        if mode == "scale1":
            from raster_bridge import project as restore_image

            batch, grid = restore_image(root, src, raster)
            rendered, nbytes, over = compile_otf(
                batch,
                SIZES,
                font_args=["--upem", str(grid), "--no-simplify"],
                font_output=font,
            )
        elif plan["winner"] == "previous":
            rendered, nbytes, over = roundtrip(
                src, SIZES, fractional=True, font_output=font
            )
        else:
            if mode == "phase":
                from enhance_study import frozen

                batch = frozen(root, src, raster)
            else:
                batch = reconstruct(root, src, raster, plan["winner"])
            rendered, nbytes, over = compile_otf(
                batch, SIZES, font_args=FONT_ARGS, font_output=font
            )
    elif mode in DIRECT:
        font_args = FONT_ARGS
        if mode in (*DYNAMIC, *FIXED):
            from cross_size import GRID

            count = (
                len(files) * (9 if mode == "collect" else 1)
                if requests is None
                else requests
            )

            def request_batch(f, x, primary):
                return acquire(root, f, x, out, count, plan_only, primary, mode)

            initial = observed if mode in MULTI else None
            if mode in DYNAMIC:
                choice = ordered_request(request_batch, files, src, initial)
            else:
                choice = request_batch(files, src, initial)
            if plan_only:
                return
            batch, correction, measured = choice
            font_args = ["--upem", str(GRID), "--no-simplify"]
        elif mode == "trace":
            batch, cost = project(root, src)
        elif mode in ("scale1", "scale4", "grid1", "grid4"):
            from scale_study import project as fit_scales

            batch, risk, correction = fit_scales(
                root, mode, observed if mode in MULTI else {256: src}
            )
            font_args = ["--upem", str(plan["grid"]), "--no-simplify"]
        elif mode in MULTI:
            if mode == "pinned":
                from pin_study import project as reconcile
            else:
                from cross_size import project as reconcile

            batch, correction = reconcile(root, observed)
            font_args = ["--upem", str(plan["grid"]), "--no-simplify"]
        elif mode == "voting":
            from voting import project as trained

            batch, risk, correction = trained(root, src)
            font_args = ["--upem", str(plan["grid"]), "--no-simplify"]
        elif mode == "phase":
            from phase_study import project as correct_phase

            batch, risk, correction = correct_phase(root, src)
        else:
            from repair import project as correct

            batch, risk, correction = correct(root, src)
        if mode in FOLDERS:
            from dense_fit import emit
            from dense_study import DENSE

            rendered, nbytes, over = emit(batch, SIZES, DENSE, False, font)
        else:
            rendered, nbytes, over = compile_otf(
                batch, SIZES, font_args=font_args, font_output=font
            )
        expected = src
    elif mode in ("master", "refined"):
        if mode == "refined":
            from master_fine import project as new_weight
        else:
            from master_study import project as new_weight

        batch, grid, expected = new_weight(root, plan, src, weight)
        rendered, nbytes, over = compile_otf(
            batch,
            SIZES,
            font_args=["--upem", str(grid), "--no-simplify"],
            font_output=font,
        )
    elif mode == "weight":
        from study import PRECISE
        from weight_study import apply

        expected = apply(spec, src, weight)
        rendered, nbytes, over = roundtrip(
            expected, SIZES, fractional=True, factor=2, **PRECISE, font_output=font
        )
    else:
        expected = calibrate(from_masks(spec, src), spec["tuning"])
        rendered, nbytes, over = roundtrip(
            expected,
            SIZES,
            fractional=True,
            factor=spec.get("factor", 2),
            font_args=spec.get("font_args", ()),
            trace_args=spec.get("trace_args", ()),
            font_output=font,
        )
    rows = []
    if mode in WEB_EDITION:
        from canvas_fit import measure as measure_canvas

        browser_tiles, browser_over = measure_canvas(batch)
    if mode in DISPLAY:
        from display_fit import LARGE, scan
        from press_study import SIZES as PRINT_SIZES

        display_errors = scan(
            str(font), len(files), PRINT_SIZES if mode in ("press13", *PRINT, "solid13", "optical13", "webcut16", "pulse16", "tuned16", "detail13","vertex13") else LARGE
        )
    if measured is not None:
        extra = supplementary_metrics(font, measured)
    for i, path in enumerate(files):
        entry = {
            "file": path.name,
            "sha256": {
                str(s): digest(path if mode in SINGLE_FINE else path / f"{s}.png")
                for s in measured[i]
            }
            if measured is not None
            else {str(s): digest(path / f"{s}.png") for s in SIZES}
            if mode in MULTI
            else digest(path),
            "preview_codepoint": f"U+{0xF0000 + i:05X}",
            "overflow": [s for s in SIZES if i + 1 in over[s]],
            "roundtrip": metrics(expected[i], rendered[expected.shape[1]][i]),
        }
        if grid_scores is not None and mode == "auto1":
            from grid_profile import CUTOFF

            entry["observation_model"] = (
                "noto1" if grid_scores[i] >= CUTOFF else "fusion1"
            )
            entry["sampling_score"] = float(grid_scores[i])
        if cost is not None:
            entry["proxy_cost"] = int(cost[i])
        if risk is not None:
            entry.update(risk=float(risk[i]))
        if correction is not None:
            entry.update(corrected=bool(correction[i]))
        if measured is not None:
            entry["fit"] = {
                str(s): metrics(v, rendered[s][i])
                for s, v in measured[i].items()
                if s in SIZES
            }
            entry["fit"].update(extra[i])
            entry["overflow"].extend(
                int(k) for k, v in extra[i].items() if v["overflow"]
            )
        elif mode in MULTI:
            entry["fit"] = {
                str(s): metrics(observed[s][i], rendered[s][i]) for s in SIZES
            }
        if mode in WEB_EDITION:
            entry["canvas_sha256"] = {
                str(s): digest(path / f"chrome-{s}.png") for s in browser_tiles
            }
            entry["canvas_fit"] = {
                str(s): dict(
                    metrics(read_png(path / f"chrome-{s}.png", s), v[i]),
                    overflow=i + 1 in browser_over[s],
                )
                for s, v in browser_tiles.items()
            }
            entry["canvas_unresolved"] = sorted(
                int(s)
                for s, item in entry["canvas_fit"].items()
                if item["changed"] or item["overflow"]
            )
        if mode in DISPLAY:
            entry["display_errors"] = display_errors.get(i, [])
        if "fit" in entry:
            entry["unresolved_sizes"] = sorted(
                set(entry["overflow"])
                | set(entry.get("display_errors", []))
                | {int(s) for s, result in entry["fit"].items() if result["changed"]}
            )
        rows.append(entry)
    for s, tiles in rendered.items():
        np.save(out / f"ink-{s}.npy", tiles, allow_pickle=False)
    save_json(
        out / "manifest.json",
        {
            "rows": rows,
            "unresolved_glyphs": sum(
                bool(row.get("unresolved_sizes", row["overflow"])) for row in rows
            )
            if "fit" in rows[0]
            else None,
            "model": digest(plan_path),
            "mode": mode,
            "winding_diagnostic": mode.startswith("signed"),
            "weight": weight,
            "raster": raster,
            "bytes": nbytes,
            "sha256": digest(font),
            "input_size": side,
            **(
                {
                    "canvas_unresolved_glyphs": sum(
                        bool(r["canvas_unresolved"]) for r in rows
                    )
                }
                if mode in WEB_EDITION
                else {}
            ),
            "mapping": "Local sequential preview PUA. No administrative mapping.",
        },
    )
    # An unscaled overview, at most the first twelve glyphs.
    gray = np.hstack([np.vstack(area(src[:12], 128)), np.vstack(rendered[128][:12])])
    Image.fromarray(255 - gray).save(out / "comparison.png")
    print(
        font,
        nbytes,
        len(rows),
        "glyphs",
        sum(bool(row["overflow"]) for row in rows),
        "out of bounds",
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument(
        "mode",
        choices=[*DIRECT, "gothic", "weight", "master", "refined"],
    )
    p.add_argument(
        "--requests",
        type=int,
        help="total additional images (defaults per glyph: collect 9, ask-panels 4, others 1)",
    )
    p.add_argument(
        "--pixels",type=int,help="total supplemental pixel budget for ask-cost (default 2016 per glyph)",
    )
    p.add_argument(
        "--plan-only",
        action="store_true",
        help="write requests.csv using only base images in each input directory",
    )
    p.add_argument("--weight", type=int, choices=[300, 500, 550, 700])
    p.add_argument(
        "--raster",
        choices=FORMATS,
        help="alternative source renderer for repair, phase or scale1",
    )
    p.add_argument("out", type=Path)
    p.add_argument(
        "images",
        nargs="+",
        type=Path,
        help="PNG files, or glyph directories with SIZE.png for multi-image recovery",
    )
    a = p.parse_args()
    if (a.weight is not None) != (a.mode in ("weight", "master", "refined")):
        p.error("specify --weight only for weight, master or refined")
    if a.raster and a.mode not in ("repair", "phase", "scale1"):
        p.error("--raster requires repair, phase or scale1")
    if a.mode in ("master", "refined") and a.weight not in (300, 550, 700):
        p.error("the master audit covers 300, 550 and 700")
    if (a.plan_only or a.requests is not None) and a.mode not in DYNAMIC:
        p.error("--plan-only and --requests require one of " + ", ".join(DYNAMIC))
    if a.mode=="ask-cost":
        if a.requests is not None:
            p.error("ask-cost accepts --pixels instead of --requests")
        a.requests=a.pixels
    elif a.pixels is not None:
        p.error("--pixels requires ask-cost")
    from panels_data import LEVELS as PANEL_SIZES
    maximum = {"collect": 9, **{m: 4 for m in SPARSE_FINE},"ask-panels":len(PANEL_SIZES),
               "ask-cost":sum(s*s for s in PANEL_SIZES)}.get(a.mode, 3) * len(
        a.images
    )
    if a.requests is not None and not 0 <= a.requests <= maximum:
        p.error(f"{'--pixels' if a.mode=='ask-cost' else '--requests'} must lie between zero and {maximum}")
    build(a.root, a.mode, a.images, a.out, a.weight, a.raster, a.requests, a.plan_only)
