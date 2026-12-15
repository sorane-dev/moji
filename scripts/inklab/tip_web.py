"""Build the portable pen from a sealed net, support arcs and fixed KAGE.

For static hosting the first proof opens without downloading a whole kanji
dictionary. Extra blocks are self-hosted. The local edition has no fetch.
"""

from argparse import ArgumentParser
from base64 import b64encode
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import subprocess
import tempfile
import zlib

import numpy as np
from fontTools.ttLib import TTFont
from safetensors.numpy import load_file

from cubic import build_otf
from fontout import credits
from sources import HERE, ROOT, fonts, hash_of
from tip_harvest import FAMILIES
from tip_labels import CHARS
from tip_space import interactions
from tip_reference import builtin, table, zip32
from viewer import WEB

OUT = Path("presets/ink-lab/nibs.html")
MIX = [
    (1, "Noto 明朝"),
    (3, "しっぽり明朝"),
    (5, "ZEN オールド明朝"),
    (7, "解星オプティ"),
    (10, "ひな明朝"),
    (12, "BIZ UD明朝"),
    (14, "Noto ゴシック"),
    (16, "ZEN 角ゴシック"),
    (19, "BIZ UDゴシック"),
    ("ZenMaruGothic-Regular", "ZEN 丸ゴシック"),
    ("KiwiMaru-Regular", "キウイ丸"),
]
FEATURED = "木三水小大永言寺教校雨花森林本文章活字明朝書体印刷美春風夏秋冬新電海空青空行川泉流読光月日山時代東京京都大阪都市横画点線学習計算機漢字日本語設計手紙図形天気雪雲天見右左王金曜世界火土田間試作支援家生自然文字筆先終始横縦画夕暮夜音最初高低密度素材角丸文字語学金銀上下言語遠近裏表元気何不上下名前左右桜葉給食松地草木相談神社"
BOOT = "木立地下牛乳平和草原石段夕空岩山参道食事友人栄養紅葉手帳季節宗教才能水音紙面建築明日朝日光雨森林小川春風計画解体教室活字筆端熱海一二新聞三木水小言寺本印新明朝活字書体青山春木花月光日行永林森雨語風雪教漢印刷新文"
SAMPLES = "一三川井口日中土大山青春海朝語機"


def brief(obj):
    return json.dumps(obj, ensure_ascii=False, allow_nan=False, separators=(",", ":")).replace(
        "<", r"\u003c"
    )


def squeeze(data):
    return b64encode(zlib.compress(data, 7)).decode("ascii")


def parameters(model):
    weights = load_file(model / "model.safetensors")
    more = load_file(model.parent / "finish/model.safetensors")
    weights.update({"finish." + key: value for key, value in more.items()})
    aim = model.parent / "aim/model.safetensors"
    if aim.is_file():
        weights.update({"aim." + key: val for key, val in load_file(aim).items()})
    return quantize(weights)


def quantize(weights):
    data = bytearray()
    spec = []
    for name in sorted(weights):
        x = weights[name]
        if name.startswith("hints.2."):
            x = np.pad(x, [(0, 4)] + [(0, 0)] * (x.ndim - 1))
        if name.startswith("rise.mix.3."):
            x = np.pad(x, [(0, 7)] + [(0, 0)] * (x.ndim - 1))
        if x.ndim == 2:
            key = name.removesuffix(".weight")
            cols = x.shape[1]
            rows = x.shape[0]
        else:
            key = (
                name.removesuffix(".bias")
                if name.replace(".bias", ".weight") in weights
                and weights[name.replace(".bias", ".weight")].ndim == 2
                else name
            )
            rows, cols = 0, len(x)
        scale = float(np.max(abs(x))) / 32767.0 or 1.0
        spec.append([key, rows, cols, scale])
        data.extend(np.rint(x / scale).astype("<i2").tobytes())
    return {"spec": spec, "data": squeeze(data)}


def wasm(folder):
    dest = folder / "nibs.wasm"
    subprocess.run(
        [
            "rustc",
            "--target=wasm32-unknown-unknown",
            "--edition=2024",
            "-Ctarget-feature=+simd128",
            "-Copt-level=3",
            "-Cpanic=abort",
            "-Clto=fat",
            "-Cstrip=symbols",
            "--crate-type=cdylib",
            str(HERE / "tip_browser.rs"),
            "-o",
            str(dest),
        ],
        check=True,
    )
    return squeeze(dest.read_bytes())


def forms(root):
    menu = []
    for i, label in MIX:
        if isinstance(i, int):
            name, sans = FAMILIES[i], i >= 14
        else:
            name, sans = i, True
        menu.append({"id": name, **builtin(root, name, label, sans)})
    return menu


def pen(root, method):
    folder = root / "nibs"
    model = folder / method
    config = json.loads((model / "config.json").read_text())
    arch = config["network"]
    if not (arch["d"] == 160 and arch["visual"] and arch["style"] and arch.get("retain")):
        raise ValueError("use a reference-residual checkpoint of width 160")
    measures = table(root)
    hands = forms(root)
    with tempfile.TemporaryDirectory() as tmp:
        core = wasm(Path(tmp))
    return dict(
        net=parameters(model),
        wasm=core,
        origin=zip32(np.concatenate([m.ravel() for m in measures])),
        hands=hands,
        weights=hash_of(model / "model.safetensors"),
        basis=config["basis"],
        finish=hash_of(folder / "finish/model.safetensors"),
        aim=hash_of(folder / "aim/model.safetensors")
        if (folder / "aim/model.safetensors").exists()
        else None,
        preset=json.loads((folder / "kage.json").read_text()),
        probes=SAMPLES,
    )


def license_info(root, dump):
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        available = fonts(root)
        used = sorted(set(FAMILIES) | {i for i, _ in MIX if isinstance(i, str)})
        copyrights = credits([available[name] for name in used], folder)
        source = {p.name: p.read_text() for p in sorted(folder.glob("*-OFL.txt"))}
    source["GlyphWiki.txt"] = (dump.parent / "LICENSE.txt").read_text(encoding="utf-8-sig")
    port_notice = root / "nibs" / "port" / "notices.txt"
    if port_notice.is_file():
        source["KAGE-code.txt"] = port_notice.read_text()
    local = root / "nibs" / "type" / "LICENSE-MIT"
    if local.exists():
        source["ttf-parser-0.25.1-MIT.txt"] = local.read_text()
        source["KanjiVG-probes.json"] = (HERE / "tip-probes.json").read_text()
        source["KanjiVG-practice.json"] = (HERE / "tip-practice.json").read_text()
    source["About.txt"] = (
        "moji / Ink Lab, experimental CFF proof.\n"
        "Built-in KAGE skeletons use GlyphWiki. See GlyphWiki.txt.\n"
        "Bundled print outlines are from Noto Serif CJK JP and Noto Sans CJK JP. See the OFL notices.\n"
        "BIZ UD comparison outlines are for viewing only. See the OFL notices.\n"
        "Reference and training cuts are listed with their OFL notices.\n"
        "Training-time stroke categories were located with KanjiVG by Ulrich Apel and contributors, "
        "CC BY-SA 3.0, https://kanjivg.tagaini.net/ . No KanjiVG paths are embedded.\n"
        "Proof fonts made solely with bundled materials are provided under the SIL Open Font License 1.1.\n"
        "Custom samples, skeletons and input outlines may have different terms. Check before sharing.\n"
    )
    return squeeze(brief(source).encode()), "Copyright 2009 GlyphWiki Project.\n" + copyrights


def proof():
    with TTFont(BytesIO(build_otf({}))) as seed:
        return {
            k: b64encode(seed.getTableData(k)).decode("ascii")
            for k in ["head", "hhea", "maxp", "OS/2", "post", "vhea"]
        }


def writer():
    program = (WEB / "native_write.js").read_text().split("function validatePreset(")[0]
    return (
        program.replace("Ink Lab Pair ", "Moji Nibs ")
        .replace(
            '"(c) 2014-2024 Adobe. Derived work under the SIL Open Font License, Version 1.1."',
            'proof.info.private?"Local proof with custom material. See notices and source terms.":'
            '"GlyphWiki Project and typeface authors. See included notices. SIL OFL 1.1."',
        )
        .replace(
            "const records=[],store=[];",
            "namesOut[0]=proof.info.credit;\n"
            '  if(proof.info.private){delete namesOut[14];namesOut[13]="Local proof. '
            'Check terms of all sources, including custom input, before redistribution.";}\n'
            "  const records=[],store=[];",
        )
    )


def package_transfer(root, method, floor):
    """Second generator. Keep the frozen initial pen available for replay."""
    from tip_prior import typical

    folder = root / "nibs" / method
    options = json.loads((folder / "config.json").read_text())
    model = folder / "model.safetensors"
    fields = dict(
        net=parameters(folder),
        floor=floor,
        mean=typical(root).round(8).tolist(),
        weights=hash_of(model),
        basis=options["basis"],
    )
    # The complete identifier changes with the prior and the checkpoint.
    payload = brief(fields).encode("utf-8")
    return dict(sha=sha256(payload).hexdigest(), data=squeeze(payload))


def edition(root, method, out, dump, limit=0, static=False, detail="ribbon"):
    base = root / "nibs"
    content = pen(root, method)
    profile = base / "transfer" / "pen.json"
    if profile.is_file() and method == "echo-long":
        settings = json.loads(profile.read_text())
        content["transfer"] = package_transfer(root, settings["model"], settings["floor"])
        if content["transfer"]["sha"] != settings["sha"]:
            raise ValueError("transfer weights or context changed")
    packet = base / "practice" / "sheet.json"
    if "transfer" in content and packet.is_file():
        study = json.loads(packet.read_text())
        if (
            study["parent"] != content["transfer"]["sha"]
            or study["basis"] != content["basis"]
            or study["reader"] != hash_of(HERE / "tip-practice.json")
            or study["source"] != hash_of(base / "atlas.jsonl")
        ):
            raise ValueError("practice sheet and pen differ")
        content["practice"] = dict(
            sha=hash_of(packet), data=squeeze(packet.read_bytes()), letters=study["letters"]
        )
    press = base / "press" / "input.json"
    if "practice" in content and press.is_file():
        from tip_press_pack import worker as pressure_worker

        profile = json.loads(press.read_text())
        if profile["parent"] != content["practice"]["sha"]:
            raise ValueError("different practice sheet for the stroke model")
        script = pressure_worker()
        content["pressure"] = dict(
            sha=hash_of(press),
            data=squeeze(press.read_bytes()),
            script=squeeze(script),
            parser=sha256(script).hexdigest(),
            frame=hash_of(WEB / "tip_press_frame.js"),
        )
        edge = base / "edge" / detail / "pen.json"
        if edge.is_file():
            detail = json.loads(edge.read_text())
            if detail["basis"] != content["basis"] or detail["press"] != hash_of(press):
                raise ValueError("edge and pressure pens differ")
            content["edge"] = {"sha": hash_of(edge), "data": squeeze(edge.read_bytes())}
            folder = base / "press/turn"
            path = folder / "compare.json"
            if path.is_file():
                results = json.loads(path.read_text())
                record = json.loads((folder / "report.json").read_text())
                if all(
                    z["traces"]["brush"]["edge"] == hash_of(edge) for z in record["faces"].values()
                ):
                    arms = results["arms"]
                    assert arms["turn"]["trace"] == hash_of(folder / "report.json")
                    assert arms["column"]["trace"] == hash_of(base / "press/column/report.json")
                    content["edgeResults"] = [
                        [
                            m["metrics"]["height"][0],
                            m["metrics"]["area"][0],
                            m["roles"][1]["change"],
                            m["roles"][2]["change"],
                            m["metrics"]["height"][3],
                            m["metrics"]["mean"],
                        ]
                        for m in (arms["column"], arms["turn"])
                    ]
        results = base / "press" / "column" / "report.json"
        if results.is_file():
            report = json.loads(results.read_text())
            for hand in report["faces"].values():
                q = hand["traces"]["draft"]
                if q["input"] != hash_of(press) or q["script"] != content["pressure"]["parser"]:
                    raise ValueError("stale pressure scores")
            if report["all"]["n"] == 48674:
                content["pressResults"] = [
                    report["all"][k]["arc"] + [report["all"][k]["mean"]]
                    for k in ("original", "practice", "combined")
                ]
    importer = base / "port" / "tip_port.wasm"
    if importer.exists():
        worker = (WEB / "tip_input.js").read_bytes() + b"\n" + (WEB / "tip_worker.js").read_bytes()
        demo = (base / "bundles" / "u20bb7-kage.txt").read_text()
        content["port"] = dict(
            wasm=squeeze(importer.read_bytes()),
            script=squeeze(worker),
            example=demo,
            engine=hash_of(importer),
            parser=sha256(worker).hexdigest(),
        )
    reader = base / "type" / "tip_face.wasm"
    if reader.exists():
        files = ["tip_input.js", "tip_hands.js"]
        if (base / "spots" / "full" / "config.json").is_file():
            from tip_discover import pack

            content["finder"] = pack(root)
            raw_demo = base / "type" / "examples.json"
            if raw_demo.is_file():
                content["papers"] = json.loads(raw_demo.read_text())
            files.extend(["tip_spots.js", "tip_sheet.js"])
        if "pressure" in content:
            files.append("tip_mass.js")
        script = b"\n".join((WEB / name).read_bytes() for name in files)
        probes = json.loads((HERE / "tip-probes.json").read_text())
        content["reader"] = dict(
            wasm=squeeze(reader.read_bytes()),
            script=squeeze(script),
            engine=hash_of(reader),
            parser=sha256(script).hexdigest(),
            # These readers use exactly the same saved-outline selector.
            # Practice measurements are a separate mode, never replayed.
            preview="903da6b6b9dac8e9bd791cf3c756d486f1fbc15f000ded78b6895f9cda4adf74",
            weighted="9a66d9b2272deff0d612e0cd4709ca2f894bc5919cf6a2765db318a0ef711077",
            previous="a3985a9f71f0c7d53c5e0c1fa8b974c3335557a696c77aa7542586ef9b076b61",
            hints=probes["hints"],
            extra=json.loads((HERE / "tip-practice.json").read_text())["hints"],
        )
    craft = base / "craft" / "pen.json"
    if "edge" in content and craft.is_file() and edge.parent.name == "ribbon":
        from craft.program import worker as craft_worker

        version = json.loads(craft.read_bytes())
        script = craft_worker()
        parser = sha256(script).hexdigest()
        if (
            version["parser"] != parser or version["reader"] != content["reader"]["engine"]
            or version["edge"] != content["edge"]["sha"] or version["pressure"] != hash_of(press)
        ):
            raise ValueError("incompatible print, craft, or stroke model")
        content["craft"] = {
            "sha":hash_of(craft),"data":squeeze(craft.read_bytes()),
            "script":squeeze(script),"parser":parser,"letters":version["frame"]["letters"],
        }
    exchange = base / "exchange" / "swap.json"
    if exchange.exists():
        content["exchange"] = squeeze(exchange.read_bytes())
        examples = base / "transfer" / "examples.json"
        if "transfer" in content and examples.is_file():
            expected = [content["weights"], content["transfer"]["sha"]]
            if json.loads(examples.read_text())["profiles"] != expected:
                raise ValueError("proofs from a different version")
            content["portfolio"] = squeeze(examples.read_bytes())
    gallery = base / "practice" / "gallery.json"
    if "portfolio" in content and "practice" in content and gallery.is_file():
        expected = [content[k]["sha"] for k in ["transfer", "practice"]]
        if json.loads(gallery.read_text())["profiles"] != expected:
            raise ValueError("typesetter or practice sheet changed")
        content["studies"] = dict(sha=hash_of(gallery), data=squeeze(gallery.read_bytes()))
    booklet = base / "press" / "masters.json"
    if "pressure" in content and booklet.is_file():
        for name, hand in json.loads(booklet.read_text()).items():
            if hand["sha"] != hash_of(fonts(root)[name]):
                raise ValueError("typeface changed for comparison")
        content["masters"] = dict(sha=hash_of(booklet), data=squeeze(booklet.read_bytes()))
    source = base / "atlas.jsonl"
    meta = json.loads((base / "atlas.json").read_text())
    if hash_of(source) != meta["sha"]:
        raise ValueError("atlas changed")
    content.update(
        dict(template=proof(), version=1, interventions=squeeze(brief(interactions(root)).encode()))
    )
    content["notices"], content["credit"] = license_info(root, dump)
    out.parent.mkdir(parents=True, exist_ok=True)
    with source.open("rb") as stream:
        chunks = {json.loads(line[: line.find(b",")].decode()[1:]): line for line in stream}
    wide = base / "wide" / "nibs"
    if (wide / "atlas.jsonl").is_file():
        new = json.loads((wide / "kage.json").read_text())
        primary = content["preset"]
        for key in ["revision", "dump_newest_only.txt", "mincho-v6.json", "gothic-v4.json"]:
            if new[key] != primary[key]:
                raise ValueError("additional skeletons use different materials")
        check = json.loads((wide / "atlas.json").read_text())
        if check["raw"] != new["kage.jsonl"] or hash_of(wide / "atlas.jsonl") != check["sha"]:
            raise ValueError("unexpected additional glyphs")
        remaining = set(CHARS["extra"]) - {"葼"}
        with (wide / "atlas.jsonl").open("rb") as stream:
            for line in stream:
                c = json.loads(line[: line.find(b",")].decode()[1:])
                if c in chunks or c not in remaining:
                    raise ValueError("unexpected or duplicate character")
                remaining.remove(c)
                chunks[c] = line
        assert not remaining
        content["extra"] = {"atlas": check["sha"], "kage": check["raw"]}
    ordered = list(
        dict.fromkeys(
            BOOT
            + FEATURED
            + "".join(
                x for k in ("show", "probes", "test", "val", "train", "extra") for x in CHARS[k]
            )
        )
    )
    ordered = [c for c in ordered if c in chunks]
    if limit:
        ordered = ordered[:limit]
    if not set(BOOT).intersection(chunks).issubset(ordered):
        raise ValueError("the limit omits required demo characters")
    if not limit:
        content["editable"] = [c["all"] for c in meta["counts"]]
        if "extra" in content:
            for j, value in enumerate(check["counts"]):
                content["editable"][j] += value["all"]
    content["letters"] = "".join(ordered)
    content["demo"] = "".join(c for c in dict.fromkeys(FEATURED) if c in ordered)
    assert len(ordered) == (min(limit, len(chunks)) if limit else len(chunks))
    first = sorted(
        set(BOOT + FEATURED + "".join(CHARS["show"]) + "".join(CHARS["probes"])) & set(ordered)
    )
    extra = [c for c in ordered if c not in first]

    def block(ids):
        return b"[" + b",".join(chunks[c].rstrip() for c in ids) + b"]"

    content["proofs"] = squeeze(block(first))
    content["sections"] = []
    for j in range(0, len(extra), 360):
        group = extra[j : j + 360]
        data = zlib.compress(block(group), 7)
        stamp = sha256(data).hexdigest()
        if static:
            dest = out.parent / "kanji" / (stamp[:18] + ".bin")
            dest.parent.mkdir(exist_ok=True)
            dest.write_bytes(data)
            info = dict(file=dest.relative_to(out.parent).as_posix(), sha=stamp)
        else:
            info = dict(blob=b64encode(data).decode("ascii"))
        content["sections"].append(dict(letters="".join(group), **info))
    return content


def retain():
    # Use identical curve splitting in the worker and the editor. The
    # legacy KAGE reader keeps its original byte sequence for edit-2.
    src = (WEB / "tip_input.js").read_text()
    basic = src[src.index("const atPoint=") : src.index("function pointRing(")]
    interval = src[src.index("function ringInterval(") : src.index("function packRing(")]
    return (
        "const retainedPath=(()=>{\n"
        + basic
        + interval
        + "\nreturn (path,a,b)=>ringInterval({curves:readRing(path)},a,b);\n})();"
    )


def emit(root, method, out, dump, limit, static, detail="ribbon"):
    doc = edition(root, method, out, dump, limit, static, detail)
    html = (WEB / "nibs.html").read_text()
    js = [writer(), retain()] + [
        (WEB / (name + ".js")).read_text()
        for name in [
            "tip_net",
            "tip_shape",
            "tip_contacts",
            "tip_move",
            "tip_read",
            "tip_files",
            "tip_specimen",
            "tip_whole",
            "tip_guard",
            "tip_paper",
            "tip_choice",
            "tip_preference",
            "tip_swap",
            "tip_transfer",
            "tip_practice",
            "tip_edge",
            "tip_edge_fit",
            "tip_joint",
            "tip_joint_pen",
            "tip_portfolio",
            "tip_press_frame",
            "tip_pressure",
            "tip_craft",
            "tip_craft_trial",
            "nibs",
        ]
    ]
    html = (
        html.replace("@@CSS@@", (WEB / "nibs.css").read_text().rstrip() + "\n\n")
        .replace("@@HOME@@", "/" if static else "index.html")
        .replace("@@REPORT@@", "report.html")
        .replace("@@JS@@", "\n".join(js))
        .replace("@@DATA@@", brief(doc))
    )
    if "@@" in html:
        raise ValueError("unresolved page template")
    out.write_text(html)
    print(out, len(doc["letters"]), out.stat().st_size, hash_of(out))


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--method", default="echo-long")
    p.add_argument("--detail", default="ribbon")
    p.add_argument("--out", type=Path, default=OUT)
    p.add_argument(
        "--dump", type=Path, default=Path("work/type-lab/sources/glyphwiki/dump_newest_only.txt")
    )
    p.add_argument("--limit", type=int, default=0)
    p.add_argument("--static", action="store_true")
    a = p.parse_args()
    emit(**vars(a))
