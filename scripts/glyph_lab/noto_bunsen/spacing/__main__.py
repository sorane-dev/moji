"""Rebuild Study Sans 0.008 and optionally extend the 0.007 comparison."""

from __future__ import annotations

import argparse
import shutil
from pathlib import Path

from noto_parts import check, sha

from .. import contacts
from ..harai.build import FILENAME
from ..joins.build import patch
from ..joins.proof import append_sheets, save_proof, warnings
from . import FONT_SHA, ROOT, VERSION, recipes
from .checks import EDIT_WARNINGS, verify_masks


def run(folder, admin, parent, sheets=None):
    check(
        sha(folder / "DATA/contacts.tsv") == contacts.LEDGER_SHA
        and sha(folder / "DATA/drawings.json") == contacts.CURVES_SHA,
        "Unexpected 0.007 drawings",
    )
    out = parent / ("BunsenStudySans-v" + VERSION)
    edits = patch(
        folder,
        admin,
        out,
        recipes(),
        contacts.VERSION,
        contacts.FONT_SHA,
        VERSION,
        FONT_SHA,
    )
    file = out / FILENAME
    qa = verify_masks(folder / FILENAME, file, admin, edits)
    flags = warnings(admin, file, edits)
    check(
        {k: v for k, v in flags.items() if v} == EDIT_WARNINGS,
        "Recheck 256px warnings",
    )
    shutil.copyfile(folder / "NOTICE.txt", out / "NOTICE.txt")
    with (out / "NOTICE.txt").open("a", encoding="utf8") as f:
        f.write(
            "\nStudy Sans 0.008. Redrew 55 GJ figures and revised 58 from 0.007,\n"
            "including components adapted from Noto Sans CJK JP Regular.\n"
            "See DATA/spacing.tsv and DATA/spacing.json for the changed drawings.\n"
        )
    if sheets is not None:
        append_sheets(file, sheets, edits, flags, "spacing", VERSION)
        # The next proof reads the original GIDs and verifies the 0.008 drawings.
        data = out / "DATA"
        data.mkdir()
        shutil.copyfile(folder / "DATA/base-0.004.tsv", data / "base-0.004.tsv")
        for name in ("spacing.tsv", "spacing.json"):
            shutil.copyfile(ROOT / name, data / name)
    else:
        save_proof(
            folder,
            out,
            admin,
            qa,
            flags,
            ROOT,
            ("spacing.tsv", "spacing.json"),
            VERSION,
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("folder", "admin", "parent"):
        parser.add_argument(arg, type=Path)
    parser.add_argument(
        "--sheets", type=Path, help="Add to 0.007 study sheets instead of packing a zip"
    )
    run(**vars(parser.parse_args()))
