#!/usr/bin/env python3
"""Exercise the optional Studio proof against the native CLI on localhost.

The default fixture exercises expansion and four hands. Optionally pass
draft JSON files from definition_draft.py to also test real proofs.
Requires playwright and an installed Chromium. No API writes are permitted.
"""

import argparse
import json
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit
from xml.etree import ElementTree

from definition_draft import studio
from playwright.sync_api import sync_playwright

BASIC = {
    "id": "proof-fixture",
    "v": 1,
    "style": "mincho",
    "kage": "99:0:0:0:0:200:200:proof-stem:0:0:0$1:0:0:94:66:94:185",
    "deps": {"proof-stem": "1:0:0:15:30:180:30"},
}
BUTTONS = [
    ("book", "light"),
    ("book", "regular"),
    ("book", "medium"),
    ("wide", "regular"),
]


def render(cli, tmp, payload, pen, weight):
    dump = tmp / "input.txt"
    glyph = payload["id"]
    rows = {**payload.get("deps", {}), glyph: payload["kage"]}
    dump.write_text("".join(f"{name}|0|{kage}\n" for name, kage in rows.items()))
    out = tmp / "out.svg"
    subprocess.run(
        [
            str(cli),
            "render",
            "--glyph",
            glyph,
            "--dump",
            str(dump),
            "--size",
            "800",
            "--out",
            str(out),
            "--weight",
            weight,
            "--finish",
            pen,
        ],
        check=True,
        stdout=subprocess.DEVNULL,
    )
    return out.read_bytes()


def path(data):
    return (
        ElementTree.fromstring(data).find("{http://www.w3.org/2000/svg}path").get("d")
    )


def check(page, args, payload, tmp):
    page.goto(args.host.rstrip("/") + studio(payload), wait_until="networkidle")
    raw = page.locator(".kage-textarea")
    assert raw.input_value() == payload["kage"]
    action = page.locator(".ink-trigger")
    if payload["style"] == "gothic":
        assert action.is_disabled()
        page.get_by_role("button", name="文選明朝 (v6)", exact=True).click()
    assert action.is_enabled()
    action.click()
    dialog = page.locator(".ink-proof")
    tabs = dialog.locator(".ink-tabs")
    spots = tabs.last.locator("button")
    for i, (pen, weight) in enumerate(BUTTONS):
        tabs.first.locator("button").nth(i).click()
        svgs = dialog.locator("svg")
        svg = svgs.first
        assert svgs.count() == 2 and svg.get_attribute("viewBox") == "0 0 200 200"
        if spots.count() > 1:
            spots.nth(1).click()
            assert svg.get_attribute("viewBox") != "0 0 200 200"
            assert svg.get_attribute("viewBox") == svgs.last.get_attribute("viewBox")
        with page.expect_download() as stream:
            dialog.get_by_role("button", name="試作 SVG を保存").click()
        download = stream.value
        assert download.suggested_filename == f"proof-{pen}-{weight}.svg"
        data = download.path().read_bytes()
        assert path(data) == svgs.last.locator("path").get_attribute("d")
        assert path(render(args.cli, tmp, payload, "original", weight)) == svg.locator(
            "path"
        ).get_attribute("d")
        other = render(args.cli, tmp, payload, pen, weight)
        if data != other:
            raise AssertionError(
                (payload["id"], pen, weight, "native and WASM paths differ")
            )
        if args.screens and pen == "book" and weight == "regular":
            dialog.screenshot(path=args.screens / (payload["id"] + "-zoom.png"))
            spots.first.click()
            dialog.screenshot(path=args.screens / (payload["id"] + ".png"))
    page.keyboard.press("Escape")
    dialog.wait_for(state="hidden")
    assert raw.input_value() == payload["kage"]
    page.get_by_role("button", name="文選ゴシック (v4)", exact=True).click()
    assert action.is_disabled()
    print(payload["id"], "4 SVG comparisons passed", flush=True)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("host")
    p.add_argument("cli", type=Path)
    p.add_argument("drafts", nargs="*", type=Path)
    p.add_argument("--chrome")
    p.add_argument("--screens", type=Path)
    args = p.parse_args()
    origin = urlsplit(args.host)
    assert origin.scheme == "http" and origin.hostname in {"127.0.0.1", "localhost"}
    assert origin.path in ("", "/") and not (origin.query or origin.fragment)
    if args.screens:
        args.screens.mkdir(parents=True, exist_ok=True)
    errors = []
    with sync_playwright() as pw, TemporaryDirectory() as name:
        browser = pw.chromium.launch(
            executable_path=args.chrome, args=["--disable-gpu"]
        )
        context = browser.new_context(
            viewport={"width": 1440, "height": 975}, service_workers="block"
        )

        def local(route):
            req = route.request
            if req.method != "GET" or not req.url.startswith(
                args.host.rstrip("/") + "/"
            ):
                errors.append((req.method, req.url[:80]))
                route.abort()
            else:
                route.continue_()

        context.route("**/*", local)
        for data in [
            BASIC,
            *(json.loads(f.read_bytes())["studio"] for f in args.drafts),
        ]:
            page = context.new_page()
            page.on("pageerror", lambda exc: errors.append(str(exc)))
            check(page, args, data, Path(name))
            page.close()
        browser.close()
        assert not errors, errors


if __name__ == "__main__":
    main()
