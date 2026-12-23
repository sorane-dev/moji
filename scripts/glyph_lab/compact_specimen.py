"""Build a local-file proof for the actual release OTCs. No local font lookup."""

import argparse
import json
from pathlib import Path

from compact_build import RELEASE
from compact_collection import inspect
from fit_roster import require
from pan_plan import digest

LAB = Path(__file__).resolve().parent


def make(bundle, out):
    tmpl = (LAB / "samples/bunsen-mincho-duo-local.html").read_text(encoding="utf-8")
    html = tmpl.split("async function detect(", 1)[0]
    require(html != tmpl, "missing proof template")
    builds = {}
    for variant, title in [
        ("Compact", "文選明朝 二面版 軽量版"),
        ("Screen", "文選明朝 二面版 画面版（試験版）"),
    ]:
        path = bundle / f"BunsenMincho-Duo-{variant}-VF.otc"
        info = inspect(path)
        builds[digest(path)] = dict(
            bytes=path.stat().st_size, variant=variant, title=title, faces=[r["sha256"] for r in info]
        )
    script = (LAB / "compact_loader.js").read_text(encoding="utf-8")
    script = script.replace("__COMPACT_FILES__", json.dumps(builds, ensure_ascii=False))
    pairs = [
        ("v0.10.0", "v" + RELEASE),
        ('"Bunsen Mincho Duo MJ","Bunsen Mincho GJ"', '"DuoProofMJ","DuoProofGJ"'),
        ('min="18" max="128"', 'min="10" max="128"'),
        (
            '<p id="status" role="status">この端末のフォントを確認しています。</p>',
            '<label for="fontFile">配布ZIPを展開し、同梱の可変OTCを選択　</label>'
            '<input id="fontFile" type="file" accept=".otc,.ttc">'
            '<p id="status" role="status">軽量版と画面版を同じテキストで切り替えられます。'
            "フォントのインストールは不要です。</p>",
        ),
        ("端末にインストールしたフォントで組みます。", "選んだOTCをこの画面でだけ読み込みます。"),
    ]
    for old, new in pairs:
        require(old in html, "outdated preview template " + old)
        html = html.replace(old, new)
    out.write_text(html + script + "</script>\n", encoding="utf-8")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("bundle", type=Path)
    p.add_argument("out", type=Path)
    make(**vars(p.parse_args()))
