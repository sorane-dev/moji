"""Rebuild Study Sans 0.007 and optionally extend the 0.006 comparison."""

from __future__ import annotations

import argparse
import shutil
from pathlib import Path

from noto_parts import check, sha

from ..harai.build import FILENAME
from ..joins import LEDGER_SHA
from ..joins import VERSION as BASE_VERSION
from ..joins.build import FONT_SHA as BASE_SHA
from ..joins.build import patch
from ..joins.proof import append_sheets, save_proof, warnings
from . import FONT_SHA, ROOT, VERSION, recipes
from .checks import COUNTERS, verify_masks


def run(folder, admin, parent, sheets=None):
    check(sha(folder / "DATA/joins.tsv") == LEDGER_SHA, "Unexpected 0.006 ledger")
    out = parent / ("BunsenStudySans-v" + VERSION)
    edits = patch(
        folder, admin, out, recipes(), BASE_VERSION, BASE_SHA, VERSION, FONT_SHA
    )
    file = out / FILENAME
    qa = verify_masks(folder / FILENAME, file, admin, edits)
    flags = warnings(admin, file, edits)
    check({k: v for k, v in flags.items() if v} == COUNTERS, "Recheck 256px warnings")
    shutil.copyfile(folder / "NOTICE.txt", out / "NOTICE.txt")
    with (out / "NOTICE.txt").open("a", encoding="utf8") as f:
        f.write(
            "\nStudy Sans 0.007. Redrew 61 GJ figures, including components adapted\n"
            "from Noto Sans CJK JP Regular. See DATA/contacts.tsv and DATA/drawings.json.\n"
        )
    if sheets is not None:
        append_sheets(file, sheets, edits, flags, "contacts", VERSION)
        # The next proof reads the original GID assignments and this ledger.
        data = out / "DATA"
        data.mkdir()
        shutil.copyfile(folder / "DATA/base-0.004.tsv", data / "base-0.004.tsv")
        for name in ("contacts.tsv", "drawings.json"):
            shutil.copyfile(ROOT / name, data / name)
    else:
        save_proof(
            folder,
            out,
            admin,
            qa,
            flags,
            ROOT,
            ("contacts.tsv", "drawings.json"),
            VERSION,
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("folder", "admin", "parent"):
        parser.add_argument(arg, type=Path)
    parser.add_argument(
        "--sheets", type=Path, help="Add to 0.006 study sheets instead of packing a zip"
    )
    run(**vars(parser.parse_args()))
