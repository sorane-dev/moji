"""Gather all bundled license texts for local and hosted WASM probes."""

from pathlib import Path


def notices(meta, repo, dump, samples=None):
    texts = [
        (
            "GlyphWiki — https://glyphwiki.org/",
            (dump.parent / "LICENSE.txt").read_text(encoding="utf-8-sig"),
        ),
        (
            "moji — https://github.com/sorane-dev/moji",
            (repo / "LICENSE-MIT").read_text(),
        ),
    ]
    if samples is not None:
        texts.insert(
            1,
            (
                "Shippori Mincho (sample impressions) — https://github.com/fontdasu/ShipporiMincho",
                (samples.parent / "OFL.txt").read_text(),
            ),
        )
    # Include every license file, including those for build dependencies.
    for pkg in sorted(meta["packages"], key=lambda p: (p["name"], p["version"])):
        if not pkg.get("source"):
            continue
        folder = Path(pkg["manifest_path"]).parent
        paths = [
            v
            for v in sorted(folder.iterdir())
            if v.is_file()
            and v.name.upper().startswith(("LICENSE", "COPYING", "LICENCE", "NOTICE"))
        ]
        if not paths:
            raise ValueError(pkg["name"])
        for v in paths:
            texts.append(
                (
                    pkg["name"] + " " + pkg["version"] + " / " + v.name,
                    v.read_text(encoding="utf-8-sig"),
                )
            )
    return "\n\n".join(t + "\n" + v.strip() for t, v in texts) + "\n"
