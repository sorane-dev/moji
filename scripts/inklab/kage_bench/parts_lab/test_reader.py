"""Portable and hosted reader smoke/interaction and native-parity checks.

Use a disposable browser context. No account, uploads, public drafts,
training requests or external networking are used (including the editor).
"""

import json
from argparse import ArgumentParser
from base64 import urlsafe_b64decode
from urllib.parse import urlsplit

import cv2
from playwright.sync_api import sync_playwright
from sources import ROOT

from . import HOME
from .compositor import printed
from .site import EXTRA, LETTERS
from .transfer import check

OUT = HOME.parent / "forms"


def verify(url, screens=False, editor=False):
    origin = urlsplit(url)
    host = origin.scheme + "://" + origin.netloc
    if editor:
        check(origin.hostname in ("localhost", "127.0.0.1"), "loopback editor required")
    offline = origin.scheme == "file"

    def trials(key):
        with (OUT / "test" / (key + ".jsonl")).open() as f:
            return {
                chr(row["omit"]): row.get("trials", []) for row in map(json.loads, f)
            }

    expected = {1: trials("batch"), 6: trials("control")}
    faults = []
    fetches = []

    def allow(route):
        loc = route.request.url
        if route.request.method != "GET" or (
            not loc.startswith("file://" if offline else host + "/")
            and not loc.startswith("blob:")
        ):
            faults.append(("network", loc[:65]))
            route.abort()
        else:
            fetches.append(loc.split("#")[0])
            route.continue_()

    with sync_playwright() as w:
        b = w.chromium.launch(
            executable_path="/usr/bin/google-chrome", args=["--disable-gpu"]
        )
        ctx = b.new_context(
            viewport={"width": 1300, "height": 944},
            locale="ja-JP",
            reduced_motion="reduce",
            accept_downloads=True,
        )
        ctx.route("**/*", allow)
        page = ctx.new_page()
        page.on("pageerror", lambda e: faults.append(("js", str(e)[:220])))
        page.on(
            "console",
            lambda m: (
                faults.append(("console", m.text[:200])) if m.type == "error" else None
            ),
        )
        page.set_default_timeout(25000)

        def done(allow_error=False):
            page.locator("body:not(.wait)").wait_for(state="attached")
            if not allow_error:
                check(
                    page.locator("#error").is_hidden(),
                    page.locator("#error").text_content(),
                )

        def root():
            return page.locator("#root").text_content().replace("\n", "")

        def revision():
            return page.locator("#draft").get_attribute("data-revision")

        def change(action):
            prior = revision()
            action()
            page.locator(f'#draft:not([data-revision="{prior}"])').wait_for(
                state="attached"
            )
            done()

        def save(name):
            if screens:
                out = OUT / "web"
                out.mkdir(exist_ok=True)
                page.screenshot(path=str(out / (name + ".png")))

        def data():
            result = page.locator("#studio").get_attribute("href")
            check(result and "#import=" in result, "missing Studio route")
            payload = json.loads(
                urlsafe_b64decode(result.split("#import=")[-1] + "===")
            )
            check(
                payload["v"] == 1
                and payload["id"].startswith("read-")
                and payload["kage"] == root(),
                "bad handoff",
            )
            for tok in payload["kage"].split("$"):
                check(tok.split(":")[-1] in payload["deps"], "missing child")
            return result, payload

        page.goto(url)
        page.locator("#draft[data-revision],#error:not([hidden])").first.wait_for(
            state="attached"
        )
        done()
        check(
            page.locator("#examples button").count() == len(LETTERS + EXTRA),
            "missing samples",
        )
        receipts = len(fetches)
        if offline:
            check(receipts == 1, fetches)
        save("reader")
        page.locator("#diff").click()
        page.select_option("#lens", index=1)
        check(
            page.locator("#base").get_attribute("viewBox") != "0 0 200 200"
            and page.locator("#proposed path").count() == 4,
            "missing zoom or difference",
        )
        page.locator("#resetView").click()
        page.locator("#diff").click()
        seen = {}
        for n, key in enumerate([1, 6]):
            if n:
                change(lambda key=key: page.select_option("#ranking", str(key)))
            for char in LETTERS:
                change(
                    lambda char=char: page.get_by_role(
                        "button", name="見本の" + char, exact=True
                    ).click()
                )
                result = expected[key][char]
                check(root() == result[0]["kage"], f"native mismatch {key} {char}")
                check(
                    page.locator("#trial option").count() == 1 + len(result),
                    "missing alternative",
                )
                _, ref = data()
                check(
                    all(
                        int(k.split("-")[0][1:], 16) != ord(char)
                        for k in ref["deps"]
                        if k.startswith("u")
                        and k[1:].split("-")[0].isalnum()
                        and all(x in "0123456789abcdef" for x in k[1:].split("-")[0])
                    ),
                    "used parent",
                )
                if char in "恫搗澗桜排":
                    flag = page.locator("#attention")
                    check(
                        flag.is_visible() == (key == 1 and char != "排"),
                        "wrong inspection scope",
                    )
                    if key == 1 and char == "恫":
                        check(
                            len(flag.locator("[aria-controls=alternatives]").all())
                            == 2,
                            "both parts need inspection",
                        )
                        flag.get_by_text("分け方を見る").click()
                        check(
                            page.locator("#divide").get_attribute("open") is not None,
                            "cannot revise the split",
                        )
                        page.locator("#divide summary").click()
                    if key == 1 and char == "搗":
                        titles = flag.locator("button").all_text_contents()
                        check(
                            titles == ["右の候補を比べる"], "should point at the right"
                        )
                        flag.locator("button").click()
                        panel = page.locator("#alternatives")
                        panel.wait_for()
                        done()
                        check(
                            root() == result[0]["kage"],
                            "preview changed the definition",
                        )
                        check(
                            panel.locator(".alternate").count() == 4, "missing choices"
                        )
                        check(
                            "島" in panel.inner_text() and "烏" in panel.inner_text(),
                            "mixed variants",
                        )
                        for width in [354, 680, 800, 1300]:
                            page.set_viewport_size({"width": width, "height": 944})
                            check(
                                page.evaluate(
                                    "document.documentElement.scrollWidth<=innerWidth"
                                ),
                                f"wide choices at {width}",
                            )
                        page.locator("#readout").evaluate(
                            "el=>el.scrollIntoView({block:'start'})"
                        )
                        save("comparison")
                        panel.locator(".inspectPart").nth(2).click()
                        shown = panel.locator("svg").evaluate_all(
                            "es=>es.map(e=>e.getAttribute('viewBox'))"
                        )
                        check(
                            len(shown) == 3
                            and len(set(shown)) == 1
                            and shown[0].endswith(" 72 72"),
                            "bad component zoom",
                        )
                        panel.locator("#otherReset").click()
                        change(
                            lambda panel=panel: panel.get_by_text(
                                "「島」を使う"
                            ).click()
                        )
                        check(
                            "u5cf6-j" in root() and "u624c-01" in root(),
                            "wrong alternate",
                        )
                        _, corrected = data()
                        check(
                            corrected["kage"] == root()
                            and "u5cf6-j" in corrected["deps"],
                            "wrong import",
                        )
                        check(
                            panel.is_hidden() and flag.is_hidden(),
                            "stale alert or preview",
                        )
                        change(lambda: page.locator("#undo").click())
                        check(
                            root() == result[0]["kage"] and flag.is_visible(),
                            "failed to restore inspection",
                        )
                        change(lambda: page.select_option("#axis", "1"))
                        check(flag.is_hidden(), "manual layout is not scored")
                        change(lambda: page.select_option("#axis", "0"))
                        check(flag.is_visible(), "automatic inspection missing")
                seen[char] = root()
            print("matched", key, len(LETTERS), flush=True)
        change(lambda: page.select_option("#ranking", "1"))
        smart = trials("adaptive")
        open_gap = trials("final")
        change(lambda: page.get_by_role("button", name="見本の排", exact=True).click())
        original = root()
        page.locator("#comparePlaces").click()
        done()
        panel = page.locator("#placements")
        check(
            panel.is_visible() and panel.locator("svg").count() == 6,
            "missing placement comparison",
        )
        btn = panel.locator(".position button")
        check(
            btn.nth(0).is_disabled() and btn.nth(1).is_enabled(), "unmarked comparison"
        )
        page.locator("#readout").scroll_into_view_if_needed()
        page.evaluate(
            "document.querySelector('#readout').scrollIntoView({block:'start'})"
        )
        save("layouts")
        page.locator("#inspectGap").click()
        frames = panel.locator("svg").evaluate_all(
            "nodes=>nodes.map(x=>x.getAttribute('viewBox'))"
        )
        check(
            len(set(frames)) == 1 and frames[0].endswith(" 64 64"), "misaligned detail"
        )
        save("layouts-zoom")
        for width in [360, 640, 970, 1300]:
            page.set_viewport_size({"width": width, "height": 944})
            check(
                page.evaluate("document.documentElement.scrollWidth<=innerWidth"),
                f"wide layout at {width}",
            )
        change(lambda: btn.nth(1).click())
        check(
            root() == smart["排"][0]["kage"] and btn.nth(1).is_disabled(),
            "adaptive placement mismatch",
        )
        change(lambda: btn.nth(2).click())
        check(
            root() == open_gap["排"][0]["kage"] and btn.nth(2).is_disabled(),
            "spacing mismatch",
        )
        change(lambda: btn.nth(0).click())
        check(root() == original and panel.is_visible(), "restore original")
        change(lambda: page.locator("#undo").click())
        check(
            root() == open_gap["排"][0]["kage"] and panel.is_hidden(),
            "stale alternate after undo",
        )
        change(lambda: page.get_by_role("button", name="見本の鮮", exact=True).click())
        page.locator("#comparePlaces").click()
        done()
        change(lambda: btn.nth(1).click())
        check(root() == smart["鮮"][0]["kage"], "unexpected new contact example")
        page.locator("#closePlacements").click()
        check(panel.is_hidden(), "cannot hide comparison")
        change(lambda: page.get_by_role("button", name="見本の恫", exact=True).click())
        first = root()
        check("u4ebb" in first, "unexpected initial reading")
        left = page.locator(".own input").first
        left.fill("恫")
        left.press("Enter")
        done()
        check(
            root() == first
            and "使えません" in page.locator(".own small").first.text_content(),
            "consulted excluded root",
        )
        left.fill("忄")
        change(lambda: left.press("Enter"))
        selected = root()
        for mode in ("8", "7", "9"):
            page.select_option("#criteria", mode)
            change(lambda: page.locator("#fit").click())
            check("u5fc4-01" in root(), "the fitter replaced the requested component")
            change(lambda: page.locator("#undo").click())
            check(root() == selected, "fit undo changed choice")
        page.select_option("#criteria", "3")
        change(lambda: page.locator("#fit").click())
        check("u5fc4-01" in root(), "manual replacement failed")
        mark = page.locator("#contacts button:not(#comparePlaces)")
        check(
            mark.count() == 1
            and "ゴシック" in mark.first.text_content()
            and "隣接" in mark.first.text_content(),
            "expected only the Gothic adjacency",
        )
        mark.first.click()
        bounds = [
            page.locator("#" + s).get_attribute("viewBox")
            for s in ("base", "proposed", "gothic")
        ]
        check(
            len(set(bounds)) == 1 and bounds[0].endswith(" 62 62"),
            "different inspection frames",
        )
        save("contact")
        page.locator("#resetView").click()
        check(
            page.locator("#base").get_attribute("viewBox") == "0 0 200 200",
            "zoom failed to reset",
        )
        page.locator("#results").evaluate("(el)=>el.scrollIntoView()")
        save("correction")
        change(lambda: page.locator("#reset").click())
        check(root() == first, "wrong initial pair")
        change(lambda: page.locator("#undo").click())
        check("u5fc4" in root(), "undo replacement")
        change(lambda: page.get_by_role("button", name="見本の指", exact=True).click())
        old = root()
        change(lambda: page.locator(".component").first.press("ArrowRight"))
        check(root() != old, "no motion")
        change(lambda: page.locator("#undo").click())
        check(root() == old, "cannot undo")
        change(lambda: page.select_option("#trial", "1"))
        check(root() == expected[1]["指"][1]["kage"], "comparison choice mistaken")
        change(lambda: page.select_option("#trial", "0"))
        change(lambda: page.select_option("#axis", "1"))
        page.locator("#divide summary").click()
        field = page.locator("#assign")
        field.scroll_into_view_if_needed()
        page.locator("#toB").click()
        rect = field.bounding_box()
        page.mouse.move(
            rect["x"] + 0.21 * rect["width"], rect["y"] + 0.41 * rect["height"]
        )
        page.mouse.down()
        page.mouse.move(
            rect["x"] + 0.21 * rect["width"], rect["y"] + 0.43 * rect["height"], steps=4
        )
        page.mouse.up()
        change(lambda: page.locator("#useSplit").click())
        check(page.locator("#mode").text_content() == "塗り直し", "manual ink")
        change(lambda: page.get_by_role("button", name="見本の草", exact=True).click())
        base = root()
        hands = set()
        for weight in ["-1", "1", "0"]:
            change(lambda weight=weight: page.select_option("#weight", weight))
            check(root() == base, "weight rewrote the root")
            hands.add(page.locator("#proposed path").first.get_attribute("d"))
        check(len(hands) == 3, "weight did not change outlines")
        links = []
        for i in [1, 2]:
            page.select_option("#view", str(i))
            links.append(data())
        page.locator("details:has(#notices) summary").click()
        for key in ["json", "svg", "notices"]:
            with page.expect_download() as download:
                page.locator("#" + key).click()
            f = download.value.path().read_text()
            if key == "json":
                cfg = json.loads(f)
                check(
                    cfg["review_only"]
                    and cfg["style"] == "gothic"
                    and cfg["kage"] == base
                    and "pixels" not in f,
                    "wrong export",
                )
            if key == "svg":
                check(
                    page.locator("#gothic path").get_attribute("d") in f, "wrong save"
                )
            if key == "notices":
                check("GlyphWiki Project" in f and "Shippori" in f, "credits")
        page.locator("#choose").click()
        page.locator("#letter").fill("草")
        change(lambda: page.locator("#print").click())
        check("u8349" not in root(), "self-reconstruction")
        blank = printed([ord("嵐")], "shippori")[0]
        upload = page.locator("#file")

        def send(pixels):
            ok, img = cv2.imencode(".png", 255 - pixels)
            check(ok, "sample")
            upload.set_input_files(
                {"name": "trial.png", "mimeType": "image/png", "buffer": img.tobytes()}
            )

        send(blank * 0)
        done(True)
        check(
            page.locator("#error").is_visible() and page.locator("#studio").is_hidden(),
            "blank kept stale preview",
        )
        change(lambda: send(blank))
        check("u98a8" in root(), "PNG reader")
        page.locator("#choose").click()
        for width in (320, 390, 768, 925, 1240):
            page.set_viewport_size({"width": width, "height": 880})
            check(
                page.evaluate("document.documentElement.scrollWidth") <= width,
                "horizontal scroll " + str(width),
            )
            if width == 390:
                page.evaluate("window.scrollTo(0,0)")
                save("reader-phone")
        check(len(fetches) == receipts, "network request after reading")
        if editor:
            for link, obj in links:
                q = ctx.new_page()
                q.goto(host + link, wait_until="networkidle")
                value = q.locator(".kage-textarea").input_value()
                check(value == obj["kage"], "lost KAGE root in editor")
                check(
                    q.locator(".ink-trigger").is_disabled()
                    == (obj["style"] == "gothic"),
                    "style lost in Studio",
                )
                q.close()
        check(not faults, faults[:3])
        ctx.close()
        b.close()
        print("assets", receipts, "studio", editor, "offline", offline, flush=True)


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--server")
    p.add_argument("--screens", action="store_true")
    p.add_argument("--editor", action="store_true")
    a = p.parse_args()
    verify(a.server or (ROOT / "read.html").resolve().as_uri(), a.screens, a.editor)
