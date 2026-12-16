"""Replay alternate readings and undo in a browser. Use a file or a local site.
Both paths run without submitting the input glyph or creating a Studio draft.
"""

import argparse
import json
import os
from base64 import urlsafe_b64decode
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import sync_playwright

from . import HOME
from .site import EXTRA, LETTERS
from .transfer import check

D = HOME.parent / "forms"


def expected():
    tasks = {}
    for group in ("test", "extra"):
        for name in ("batch", "recovered"):
            with (D / group / (name + ".jsonl")).open() as f:
                for row in map(json.loads, f):
                    char = chr(row["omit"])
                    if char not in LETTERS + EXTRA:
                        continue
                    if name == "batch":
                        sizes = row.get("trials") or []
                        tasks[char] = [sizes[0]["kage"] if sizes else None]
                    else:
                        pairs = row["pairs"][:3]
                        tasks[char].append(
                            [
                                r["trial"]["kage"]
                                for r in pairs
                                if r.get("trial") and r["axis"] == pairs[0]["axis"]
                            ]
                        )
    return tasks


def confirm(url, browser, screens=False, quick=False, editor=False):
    expect = expected()
    origin = urlsplit(url)
    check(
        origin.scheme == "file" or origin.hostname in ("127.0.0.1", "localhost"),
        "local test only",
    )
    requests = []
    errors = []
    with sync_playwright() as p:
        options = (
            {"executable_path": os.environ.get("CHROME", "/usr/bin/google-chrome")}
            if browser == "chromium"
            else {}
        )
        app = getattr(p, browser).launch(**options)
        ctx = app.new_context(
            viewport={"width": 1220, "height": 940},
            locale="ja-JP",
            service_workers="block",
            reduced_motion="reduce",
        )

        def allow(route):
            who = urlsplit(route.request.url)
            if who.scheme == "blob":
                route.continue_()
            elif route.request.method == "GET" and (who.scheme, who.netloc) == (
                origin.scheme,
                origin.netloc,
            ):
                requests.append(who.path)
                route.continue_()
            else:
                errors.append(who.netloc)
                route.abort()

        ctx.route("**/*", allow)
        page = ctx.new_page()
        page.set_default_timeout(45000)
        page.on("pageerror", lambda e: errors.append(str(e)[:100]))
        get = page.locator

        def ready(failed=False):
            get("body:not(.wait)").wait_for(state="attached")
            check(
                get("#error").is_visible() == failed,
                (page.url, get("#error").text_content()),
            )

        def update(call):
            before = get("#draft").get_attribute("data-revision")
            call()
            get(
                f'#draft:not([data-revision="{before}"]),#error:not([hidden])'
            ).first.wait_for(state="attached")
            ready()

        def root():
            v = get("#root").text_content().replace("\n", "")
            link = get("#studio").get_attribute("href")
            data = json.loads(urlsafe_b64decode(link.split("#import=")[-1] + "==="))
            check(data["kage"] == v, "studio root")
            return v

        def choose(c):
            page.get_by_role("button", name="見本の" + c, exact=True).click()

        def compare():
            get("#inspectReadings").click()
            ready()
            get("#otherPrints.pooled").wait_for()

        def screen(label):
            if screens:
                folder = D / "web"
                folder.mkdir(exist_ok=True)
                get("#alternatives").screenshot(path=folder / (label + ".png"))

        page.goto(url + "#u606b/pool")
        get("#otherPrints.pooled,#error:not([hidden])").first.wait_for()
        ready()
        assets = len(requests)
        count = 0
        chars = (
            "恫搗澗藕藪訒牣" if quick else "恫" + (LETTERS + EXTRA).replace("恫", "")
        )
        for i, c in enumerate(chars):
            if i:
                update(lambda c=c: choose(c))
                compare()
            old, items = expect[c]
            check(
                get("#ranking").input_value() == "12" and root() == items[0],
                (c, "unexpected first proposal"),
            )
            check(get("#method").text_content(), "missing method")
            cards = get("#otherPrints .alternate")
            distinct = list(dict.fromkeys(items + ([old] if old else [])))
            check(cards.count() == len(distinct) + 1, (c, cards.count(), len(distinct)))
            check(get("#otherPrints .using").count() == 1, "wrong active card")
            check(
                get("#otherPrints .applyPart").count() == len(distinct) - 1,
                "lost button",
            )
            if c in "恫搗牣":
                screen(c + "-pooled")
                get("#jumpMismatch").click()
                check(
                    get("#paintMismatch").get_attribute("aria-pressed") == "true",
                    "no color key",
                )
                boxes = get("#otherPrints .inspectPart svg").evaluate_all(
                    "a=>a.map(z=>z.getAttribute('viewBox'))"
                )
                check(
                    boxes and len(set(boxes)) == 1 and boxes[0] != "0 0 200 200",
                    "wrong detail",
                )
                screen(c + "-delta")
                get("#otherReset").click()
                get("#paintMismatch").click()
                check(
                    get("#paintMismatch").get_attribute("aria-pressed") == "false",
                    "highlight remains",
                )
            for j, t in enumerate(distinct[1:], 2):
                if quick and j > 2 and c not in "恫牣":
                    break
                if j > 2:
                    compare()
                update(
                    lambda j=j, cards=cards: cards.nth(j).locator(".applyPart").click()
                )
                check(
                    root() == t and get("#alternatives").is_hidden(),
                    (c, j, "wrong applied draft"),
                )
                update(lambda: get("#undo").click())
                check(root() == items[0], (c, j, "undo failed"))
                count += 1
            if i % 5 == 0:
                print(c, count, flush=True)
        page.set_viewport_size({"width": 360, "height": 805})
        update(lambda: choose("恫"))
        update(lambda: page.select_option("#ranking", "1"))
        check(root() == expect["恫"][0], "old trial missing")
        update(lambda: get("#reread").click())
        check(
            root() == expect["恫"][1][0] and get("#otherPrints.pooled").is_visible(),
            "cannot reread",
        )
        check(
            page.evaluate("document.documentElement.scrollWidth<=window.innerWidth+1"),
            "phone overflow",
        )
        screen("pool-phone")
        update(lambda: page.select_option("#ranking", "1"))
        choose("藕")
        ready(True)
        check(
            get("#reread").is_enabled()
            and get("#studio").get_attribute("href") is None,
            "stale draft after failed read",
        )
        update(lambda: get("#reread").click())
        check(
            root() == expect["藕"][1][0] and get("#otherPrints.pooled").is_visible(),
            "failed to recover missing draft",
        )
        studio = None
        if get("#variantsHelp").is_visible():
            update(lambda: choose("訒"))
            left = get(".own input").first
            right = get(".own input").last
            left.fill("u8a01-01@3")
            update(lambda: left.press("Enter"))
            check("u8a01-01@3" in root(), "wrong revision")
            right.fill("u5203-g02")
            update(lambda: right.press("Enter"))
            check(
                "u5203-g02" in root()
                and "部品名まで同じ" in get("#expected").text_content(),
                "missing regional drawing",
            )
            chosen = root()
            left.fill("u8a01-01@99999")
            left.press("Enter")
            ready()
            check(
                "辞書にありません" in get(".own small").first.text_content()
                and root() == chosen,
                "missing version was silently changed",
            )
            right.fill("訒")
            right.press("Enter")
            ready()
            check(
                root() == chosen
                and "使えません" in get(".own small").last.text_content(),
                "excluded character leaked back",
            )
            for mode in ["8", "7", "9", "3"]:
                page.select_option("#criteria", mode)
                update(lambda: get("#fit").click())
                check(
                    "u8a01-01@3" in root() and "u5203-g02" in root(),
                    "substituted instead of aligning",
                )
            studio = get("#studio").get_attribute("href")
            data = json.loads(urlsafe_b64decode(studio.split("#import=")[-1] + "==="))
            db = json.loads((D.parent / "regional/all.json").read_bytes())
            check(
                all(data["deps"][n] == db[n] for n in ("u8a01-01@3", "u5203-g02")),
                "lost pinned data",
            )
            check(
                page.evaluate(
                    "document.documentElement.scrollWidth<=window.innerWidth+1"
                ),
                "alternate overflow",
            )
        check(not errors and len(requests) == assets, (errors, requests[assets:]))
        if editor and studio:
            check(
                origin.hostname in ("127.0.0.1", "localhost")
                and studio.startswith("/kage-editor/"),
                "use local Studio",
            )
            link = ctx.new_page()
            link.goto(
                origin.scheme + "://" + origin.netloc + studio, wait_until="networkidle"
            )
            check(
                link.locator(".kage-textarea").input_value() == data["kage"],
                "different edition in Studio",
            )
            print("pinned handoff ok", flush=True)
            link.close()
        print(
            browser,
            app.version,
            "printed",
            len(chars),
            "edited and undone",
            count,
            "requests after load",
            len(requests) - assets,
        )
        ctx.close()
        app.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path")
    parser.add_argument(
        "--browser", choices=("chromium", "firefox", "webkit"), default="chromium"
    )
    parser.add_argument("--screens", action="store_true")
    parser.add_argument("--quick", action="store_true")
    parser.add_argument("--editor", action="store_true")
    a = parser.parse_args()
    confirm(
        a.path if "://" in a.path else Path(a.path).resolve().as_uri(),
        a.browser,
        a.screens,
        a.quick,
        a.editor,
    )
