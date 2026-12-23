"""Verify a local Duo OTC in Chromium without installing it. Linux, fontconfig and Playwright."""

import argparse
import csv
import os
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from xml.sax.saxutils import escape

from duo_otc import HASHES, name, require, verify
from duo_otc_specimen import gj_characters, store
from playwright.sync_api import sync_playwright

SAMPLE = Path(__file__).resolve().parent / "samples/bunsen-mincho-duo-local.html"
MJ, GJ = "BunsenMinchoDuoMJ-Regular", "BunsenMinchoGJRegular"


def check_all_numbers(page, root):
    """Compare each available choice to the supplied TSVs, including alternate IVSes."""
    for group in ("MJ", "GJ"):
        entries = {}
        field = "original_name" if group == "MJ" else "gj_name"
        with (root / group / "sources.tsv").open(encoding="utf-8") as file:
            for row in csv.DictReader(file, delimiter="\t"):
                key = row[field].upper()
                if len(key) == 8 and key.startswith(group) and key[2:].isdigit():
                    entries[key] = [
                        "".join(chr(int(n[2:], 16)) for n in s.split())
                        for s in row["sequences"].split(" | ")
                        if s
                    ]
        require(len(entries) == (59161 if group == "MJ" else 9420), "incomplete name list")
        page.evaluate(
            """expected => {
                const id = document.querySelector("#number");
                const choices = document.querySelector("#sequence");
                for (const [name, values] of Object.entries(expected)) {
                    id.value = name;
                    id.dispatchEvent(new Event("input"));
                    const options = document.querySelector("#choice").hidden ?
                        [] : Array.from(choices.options, item => item.value);
                    if (options.length !== values.length || options.some((s,i) => s !== values[i]))
                        throw Error("Wrong sequences for " + name);
                }
            }""",
            entries,
        )
        print(group, len(entries), "names", sum(map(len, entries.values())), "sequences", flush=True)


def check_lookup(page, root, mode, width, output):
    picker = page.locator("#maps")
    page.locator("summary").click()
    number = page.locator("#number")
    entry = page.locator("#choice")
    for group in ("MJ", "GJ"):
        picker.set_input_files(root / group / "sources.tsv")
        page.locator("#loaded").filter(has_text=group).wait_for(timeout=5000)
    if mode == "regular" and width == 1240:
        check_all_numbers(page, root)
    number.fill("GJ009421")
    require(not entry.is_visible() and "収録" in page.locator("#problem").inner_text(), "unknown GJ")
    number.fill("MJ003719")
    require(not entry.is_visible() and "符号列" in page.locator("#problem").inner_text(), "unmapped MJ")
    number.fill("mj059400")
    page.locator("#sequence").select_option(label="U+535A U+E010B")
    page.locator("#sample").fill("")
    page.locator("#insert").click()
    number.fill("ＧＪ９４２０")
    require(entry.is_visible() and page.locator("#glyph").inner_text() == "\U0010ef26", "wrong GJ mapping")
    page.locator("#insert").click()
    require(page.locator("#sample").input_value() == "\u535a\U000e010b\U0010ef26", "wrong mixed text")
    require(page.evaluate("document.body.scrollWidth <= window.innerWidth"), "lookup overflow")
    page.screenshot(path=output / f"lookup-{mode}-{width}.png", full_page=True)
    page.locator("summary").click()
    page.locator("#reset").click()


def variant(browser, mode, chars, output, root):
    page = browser.new_page(offline=True, viewport=dict(width=1240, height=1000))
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    requests = []
    page.on("request", lambda event: requests.append(event.url))
    page.goto(SAMPLE.as_uri())
    page.locator("#status[data-mode]").wait_for(timeout=10000)
    require(page.locator("#status").get_attribute("data-mode") == mode, "incorrect local font detection")
    require(page.locator("#weight").is_disabled() == (mode == "regular"), "wrong slider state")
    for width in (390, 1240):
        page.set_viewport_size(dict(width=width, height=1000))
        page.reload()
        page.locator("#editor").wait_for(timeout=10000)
        require(page.evaluate("document.body.scrollWidth <= window.innerWidth"), "horizontal overflow")
        page.screenshot(path=output / f"{mode}-{width}.png", full_page=True)
        sample = page.locator("#sample")
        for key in ("mj", "gj"):
            buttons = page.locator("#" + key + " button").all()
            require(len(buttons) == 6, "missing character cards")
            for button in buttons:
                text = button.locator("span").text_content()
                sample.fill("明朝")
                sample.evaluate("el => el.setSelectionRange(1,1)")
                button.click()
                require(sample.input_value() == "明" + text + "朝", "lost character or variation selector")
        page.locator("#reset").click()
        check_lookup(page, root, mode, width, output)
    page.evaluate(
        """chars => {
      for (const id of ["automatic", "explicit"]) {
        const p = document.createElement("p");
        p.id = id;
        p.className = "local";
        if (id === "automatic") p.style.fontFamily = '"Bunsen Mincho Duo MJ"';
        p.textContent = "明" + chars + "朝";
        p.style.overflowWrap = "anywhere";
        document.body.append(p);
      }
    }""",
        chars,
    )
    cdp = page.context.new_cdp_session(page)
    cdp.send("DOM.enable")
    cdp.send("CSS.enable")
    doc = cdp.send("DOM.getDocument")["root"]["nodeId"]

    def fonts(selector):
        node = cdp.send("DOM.querySelector", {"nodeId": doc, "selector": selector})
        used = cdp.send("CSS.getPlatformFontsForNode", node)["fonts"]
        return {f["postScriptName"]: f["glyphCount"] for f in used}

    rows = {}
    weights = [400] if mode == "regular" else [300, 400, 500, 600, 700]
    for w in weights:
        if mode == "variable":
            page.locator("#weight").fill(str(w))
        require(page.locator("#wval").text_content() == str(w), "weight control did not update")
        selected = fonts("#explicit")
        require(selected == {MJ: 2, GJ: len(chars)}, f"unexpected browser fallback {selected}")
        rows[w] = {"primary_only": fonts("#automatic"), "with_fallback": selected}
        for group in ("mj", "gj"):
            card = page.locator("#" + group + " button:first-child span")
            rows[w][group] = sha256(card.screenshot()).hexdigest()
        print(mode, w, rows[w]["primary_only"], selected, flush=True)
    for group in ("mj", "gj"):
        require(len({r[group] for r in rows.values()}) == len(weights), f"frozen {group} weight")
    require(not errors, errors)
    require(requests and set(requests) == {SAMPLE.as_uri()}, "unexpected external resource")
    page.close()
    return rows


def run(root, output, executable):
    output.mkdir(parents=True, exist_ok=True)
    chars = gj_characters(root / "GJ/sources.tsv")
    results = {}
    with sync_playwright() as api:
        for mode in HASHES:
            path = root / name("collection", mode)
            info = verify(path, mode)
            with TemporaryDirectory() as tmp:
                folder = Path(tmp)
                (folder / "fonts").mkdir()
                (folder / "fonts" / path.name).symlink_to(path.resolve())
                config = folder / "fonts.conf"
                loc = escape(str(folder))
                config.write_text(
                    f"<fontconfig><dir>{loc}/fonts</dir><cachedir>{loc}/cache</cachedir>"
                    "<include>/etc/fonts/fonts.conf</include></fontconfig>",
                    encoding="utf-8",
                )
                env = {
                    **os.environ,
                    "FONTCONFIG_FILE": str(config),
                    "XDG_CACHE_HOME": str(folder / "cache"),
                }
                browser = api.chromium.launch(headless=True, executable_path=executable, env=env)
                try:
                    results[mode] = dict(
                        browser=browser.version,
                        sha256=info["sha256"],
                        rows=variant(browser, mode, chars, output, root),
                    )
                finally:
                    browser.close()
    for key in ("mj", "gj"):
        require(
            results["regular"]["rows"][400][key] == results["variable"]["rows"][400][key], "wrong default"
        )
    store(output / "chromium.json", results)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("root", type=Path, help="Extracted Duo OTC archive")
    parser.add_argument("output", type=Path)
    parser.add_argument("--executable", default="/usr/bin/google-chrome")
    run(**vars(parser.parse_args()))
