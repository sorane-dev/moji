"""Bundle the calibrated panel, the curve library and the standalone kana editor."""

from argparse import ArgumentParser
from pathlib import Path
from types import SimpleNamespace

import numpy as np

from air_book import Layout
from cap_infer import Artist
from design_kit import pack, brief
from elastic_ink import scales
from kana_controls import revise, response
from small_kana import PAIRS, read as small
from syllable_extra import DEST, EXTRA, SLOTS
from marks_data import VOICED
from kana_data import SEQUENCE, PANEL, read, index, positions, files
from kana_fit import KANA
from panel_context import PLATES, read_json
from sources import HERE, ROOT, hash_of
from syllables import FOLDER, stamp
from syllable_font import outline_slots

WEB = HERE / "web"
REFERENCES = "".join(dict.fromkeys(PLATES["both"] + PLATES["four"]))


def support(root):
    names = files(root)
    folder = root / "kana-atlas"
    notices = (folder / "Training-OFL.txt").read_text()
    info = read_json(folder / "authors.json")["authors"]
    for n in PANEL["test"][::2][:2]:
        t = (names[n].parent / "OFL.txt").read_text().strip()
        notices += "\n\n" + n.split("-")[0] + "\n" + t
        info += "\n" + t.split("\n")[0]
    return dict(licenses=notices, authors=info)


def kernel(root):
    folder = root / FOLDER
    src = read_json(folder / "source.json")
    if stamp() != src["rust"] or src["binary"]["layout.wasm"] != hash_of(folder / "layout.wasm"):
        raise ValueError("run syllables.py --compile first")
    return pack((folder / "layout.wasm").read_bytes())


def block(x, kind="<f4"):
    return pack(np.asarray(x, dtype=kind).tobytes())


def models(root, layout):
    rules = layout.rule
    choice = layout.choice
    d = layout.atlas.design.data
    z = (d["properties"] - rules.mean) / rules.scale
    w = choice.prior
    np.testing.assert_allclose(
        rules.basis[:, :, :40].transpose(2, 0, 1), z * np.sqrt(w)[:, None, None]
    )
    assert rules.basis.shape == (108, 26, 144)
    assert np.allclose(choice.raw.mean((0, 1)), 1.0)
    metric = choice.meta["models"]["morph"]["metric"]
    assert not any(metric[8:])
    bases = [revise(rules, KANA, np.zeros((len(KANA), 26)), *args) for args in np.eye(5)]
    tol = scales(rules, index(KANA))
    tol[:, 0] *= 0.35
    tol[:, 9] *= 1.8
    form = layout.library
    codes = []
    controls = []
    with np.load(root / "kana-cubic" / "splines.npz") as zf:
        for c in KANA:
            for item in form.forms[c]:
                tag = item["tag"]
                codes.append(form.codes[tag].ravel())
                controls.append(zf[tag].ravel())
    addon = read_json(root / DEST / "extra.json")
    path = root / DEST / "extra.npz"
    assert (
        addon["faces"] == PANEL["train"]
        and addon["sha"] == hash_of(path)
        and addon["letters"] == SLOTS
    )
    forms = {**form.forms, **addon["forms"]}
    with np.load(path) as f:
        for c in SLOTS:
            for row in forms[c]:
                tag = row["tag"]
                codes.append(f[tag + "-codes"].ravel())
                controls.append(f[tag].ravel())
        mean = np.vstack((rules.mean, f["mean"]))
        std = np.vstack((rules.scale, f["scale"]))
        raw = f["measure"] - f["mean"]
        z = np.concatenate([z, raw / f["scale"]], 1)
        empirical = raw.transpose(1, 2, 0) * np.sqrt(w)
        more = np.stack([response(empirical, args) for args in np.eye(5)])
        bases = np.concatenate([bases, more], 1)
        t = scales(SimpleNamespace(scale=f["scale"]), np.arange(len(SLOTS)))
        t[:, 0] *= 0.35
        t[:, 9] *= 1.8
        tol = np.vstack([tol, t])
        ratio = np.column_stack([layout.contrast, f["ratio"]])
    counter = layout.counter
    obs = read(root)[positions("test")[:4]][:, index(REFERENCES)]

    def integer(key, resolution):
        row = np.rint(d[key].astype(float) * resolution)
        assert row.min() >= 0 and row.max() < 65536
        # Group bytes by significance before DEFLATE.
        return [resolution, block(row.astype("<u2").view("u1").reshape(-1, 2).T, "u1")]

    return dict(
        letters=SEQUENCE + SLOTS,
        observed=SEQUENCE,
        inventory=KANA + SLOTS,
        kana=KANA,
        extra=EXTRA,
        vertical=addon["vertical"],
        floating=addon["marks"],
        voiced=VOICED,
        small={
            **PAIRS,
            **dict(
                zip(
                    "ㇰㇱㇲㇳㇴㇵㇶㇷㇸㇹㇺㇻㇼㇽㇾㇿ",
                    "クシストヌハヒフヘホムラリルレロ",
                    strict=True,
                )
            ),
        },
        little={k: a.tolist() for k, a in small(root).items()},
        samples=PLATES,
        faces=PANEL["train"],
        chart=REFERENCES,
        reference=block(obs, "u1"),
        powers=w.tolist(),
        noise=rules.noise.tolist(),
        share=rules.basis[0, 0, 40],
        local=rules.basis[0, 0, 66],
        average=mean.tolist(),
        spread=std.tolist(),
        tolerance=tol.tolist(),
        pose=block(z),
        changes=block(bases),
        ratio=block(ratio),
        histograms=integer("endings", 81920),
        drawings=integer("drawing", 131072),
        normalize=d["scale"].tolist(),
        morph=metric[:8],
        old=d["strength"].tolist(),
        layout=layout.graph.data,
        coefficients=layout.coef,
        white={
            c: [m, s, b.tolist(), a.tolist()]
            for c, m, s, b, a in zip(
                counter.letters,
                counter.mu,
                counter.scale,
                counter.bounds,
                counter.latent,
                strict=True,
            )
        },
        forms=forms,
        code=block(np.concatenate(codes)),
        curves=block(np.concatenate(controls), "<i2"),
        version=[form.stamp, layout.token, counter.token, choice.sha, addon["sha"]],
    )


def pens(root):
    result = {}
    for mode in ("plain", "synth"):
        v = Artist(root, mode)
        result[mode] = dict(
            h=v.heads,
            center=v.center.tolist(),
            sigma=v.sigma.tolist(),
            layers={k: block(x) for k, x in sorted(v.w.items())},
            sha=v.sha,
        )
    return result


def sources(root):
    data = models(root, Layout(root))
    data.update(support(root))
    data["font"] = outline_slots(data)
    data["binary"] = kernel(root)
    data["pens"] = pens(root)
    voice = read_json(root / DEST / "voice.json")
    path = root / DEST / "voice.npy"
    assert (
        hash_of(path) == voice["sha"]
        and voice["letters"] == VOICED
        and voice["cuts"] == PANEL["train"]
    )
    data["concessions"] = block(np.load(path))
    data["version"].extend([voice["sha"], hash_of(root / "small-kana/model.npz")])
    return data


def exporter():
    native = (WEB / "native_write.js").read_text()

    def part(left, right):
        return native[native.index(left) : native.index(right)]

    text = (WEB / "syllable_write.js").read_text()
    text = text.replace(
        "  /* SHARED CFF PRIMITIVES */", part("  const join=pieces", "  let hash=21661")
    )
    text = text.replace("  /* SHARED TOP DICT */", part("  function topDict(", "  tables.hmtx="))
    text = text.replace(
        "  /* SHARED SFNT AND ZIP */",
        part("  const records=[],store=[]", "function validatePreset"),
    )
    return text


def program():
    linear = (WEB / "design_net.js").read_text().split("// Signed distance")[0]
    return (
        '"use strict";\n'
        + linear[linear.index("const vector=") :]
        + (WEB / "syllable_math.js").read_text()
        + (WEB / "syllable_tips.js").read_text()
        + (WEB / "syllable_marks.js").read_text()
        + exporter()
        + (WEB / "syllable_work.js").read_text()
    )


def main(root, output, inspect):
    data = sources(root)
    if inspect:
        for k, v in data.items():
            if len(brief(v)) > 10000:
                print(k, len(brief(v)))
    html = (WEB / "syllables.html").read_text()
    css = (WEB / "syllables.css").read_text()
    js = "\n".join(
        (WEB / ("syllable_" + part + ".js")).read_text()
        for part in ("app", "panel", "desk", "hand", "storage")
    )
    html = html.replace("<!--STYLE-->", "<style>" + css + "</style>")
    html = html.replace("<!--MODALS-->", (WEB / "syllable_dialogs.html").read_text())
    body = "const packed=" + brief(data) + ";\n" + program() + "\n" + js
    assert "</script" not in body.lower()
    html = html.replace("<!--APP-->", '<script>"use strict";\n' + body + "</script>")
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(html)
    print(output, output.stat().st_size, hash_of(output))


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--output", type=Path, default=ROOT / FOLDER / "syllables.html")
    p.add_argument("--inspect", action="store_true")
    main(**vars(p.parse_args()))
