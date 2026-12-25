"""Evaluate the chosen local fragment refinements on whole single-image glyphs."""

import argparse
from pathlib import Path

import torch
from micro_policy import GROUP, LABEL, Micro
from rescan_study import study

if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("parts", nargs="+", choices=("gj", "cal_test", "view_gj", "ivs"))
    a = p.parse_args()
    torch.set_num_threads(1)
    for part in a.parts:
        study(a.root, part, reader_class=Micro, group=GROUP, label=LABEL)
