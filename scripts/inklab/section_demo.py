"""Small offline edition of the portable section solver and reference fonts."""

from argparse import ArgumentParser
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from section_page import publish
from weight import parser, generate
from cut_profiles import KIT, load_kit

STANDARD = "森雪杜林図書語春山月のとあい、。"
SAMPLES = {
    "ud-mincho": STANDARD + "鬱響晴朝橋印活字漢",
    "ud-gothic": STANDARD + "鬱響晴朝橋印活字漢",
    "mincho": STANDARD,
    "gothic": STANDARD,
    "klee": STANDARD,
}


def make(folder, out, reuse=False):
    engine, catalog = load_kit()
    entries = {}
    for k, text in SAMPLES.items():
        p = folder / k
        if not reuse:
            flags = parser().parse_args(
                ["--out", str(p), "--profile", k, "--text", text, "--method", "bridge", "--editor"]
            )
            generate(flags, engine, catalog)
        page = (p / "editor.html").read_text(encoding="utf8")
        raw = page.split('id="data">', 1)[1].split("</script>", 1)[0]
        doc = json.loads(raw)[k]
        print(k, len(doc["bytes"]), doc["n"], flush=True)
        assert len(text) == doc["n"]
        entries[k] = doc
    publish(entries, out)


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--save", type=Path)
    p.add_argument("--reuse", action="store_true")
    p.add_argument("--out", type=Path, default=KIT.parent / "intervals.html")
    a = p.parse_args()
    if a.reuse and not a.save:
        p.error("--reuse requires --save")
    if a.save:
        make(a.save, a.out, a.reuse)
    else:
        with TemporaryDirectory() as tmp:
            make(Path(tmp), a.out)
