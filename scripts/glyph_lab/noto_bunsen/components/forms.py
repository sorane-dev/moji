"""Resolve distinctions lost when naming an entire side as one ideograph."""

from __future__ import annotations

from .. import figure_right

FORMS = {
    "奚": ("sweep", "claws"),
    "畐": ("separated", "three-cells", "post-joined"),
    "申": ("closed",),
    "穴": ("vertical-bar", "vertical-plain", "dot-bar", "dot-plain"),
}
PROBES = {"穴": "hole-bar", "奚": "top-sweep", "畐": "tiers-three", "申": "stem-closed"}


def observe(name, image):
    if name in PROBES:
        top = figure_right.observe(image, PROBES[name])
        if top in FORMS[name]:
            return top
    return None
