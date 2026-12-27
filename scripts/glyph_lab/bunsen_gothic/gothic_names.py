"""Read the localized named weights of a two-face Bunsen Gothic collection."""

from __future__ import annotations

import argparse
import json
from functools import cached_property
from pathlib import Path

import freetype as ft


def languages(records):
    """Rank every language present, including the Japanese Windows records."""
    order = [(3, 1, 1033), (3, 1, 1041), (1, 0, 0)]
    for r in records:
        lang = r.platform_id, r.encoding_id, r.language_id
        if lang not in order:
            order.append(lang)
    return tuple(order)


class LocalizedFace(ft.Face):
    # freetype-py 2.5.1 sorts an unlisted language as None. For the GJ Regular
    # instance, comparing that with the English integer priority raises TypeError.
    @cached_property
    def language_order(self):
        return languages(self.get_sfnt_name(i) for i in range(self.sfnt_name_count))

    def get_best_name_string(self, nameID, default_string="", preferred_order=None):
        return super().get_best_name_string(
            nameID, default_string, preferred_order or self.language_order
        )


def inspect_weights(path):
    result = []
    for i in (0, 1):
        face = LocalizedFace(str(path), index=i)
        info = face.get_variation_info()
        if face.num_faces != 2 or len(info.axes) != 1:
            raise ValueError("Expected two variable faces")
        axis = info.axes[0]
        if (axis.tag, axis.minimum, axis.default, axis.maximum) != (
            "wght",
            300,
            400,
            700,
        ):
            raise ValueError("Expected a wght axis with the default at 400")
        weights = [(r.name, r.coords[0]) for r in info.instances]
        expected = [
            ("Light", 300),
            ("Regular", 400),
            ("Medium", 500),
            ("SemiBold", 600),
            ("Bold", 700),
        ]
        if weights != expected:
            raise ValueError(f"Unexpected instances for face {i}: {weights}")
        result.append(
            {"face": i, "family": face.family_name.decode(), "weights": dict(weights)}
        )
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("font", type=Path)
    print(
        json.dumps(
            inspect_weights(parser.parse_args().font), indent=2, ensure_ascii=False
        )
    )
