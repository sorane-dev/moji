"""Portable arrangement of recognized parts, independent of drawing and weight.

A binary split may itself have a compound right side (including the last
two parts of ⿲). The question mark preserves the whole unclassified side.
Nothing here has a font path, GID, contour index or coordinate.
"""

from dataclasses import dataclass

from noto_parts import check

HEADS = {"衤": ("dot", "vertical"), "礻": ("dot", "vertical"), "示": ("bars",)}
DESCRIPTION = {"dot": "点", "vertical": "縦画", "bars": "横画二本"}


@dataclass(frozen=True)
class Structure:
    left: str
    head: str

    def __post_init__(self):
        check(
            isinstance(self.left, str)
            and self.left in HEADS
            and self.head in HEADS[self.left],
            f"Unsupported left part {self.left} with {self.head}",
        )

    def describe(self):
        return f"{self.left}（{DESCRIPTION[self.head]}）"

    def tree(self):
        return {
            "op": "⿰",
            "children": [{"part": self.left, "head": self.head}, {"part": "?"}],
        }

    @classmethod
    def parse(cls, value):
        check(
            isinstance(value, dict) and value.get("op") == "⿰",
            "Expected a left/right structure",
        )
        children = value.get("children")
        check(
            isinstance(children, list)
            and len(children) == 2
            and isinstance(children[0], dict),
            "Expected two child nodes",
        )
        shape = cls(children[0].get("part"), children[0].get("head"))
        check(
            shape.tree() == value,
            "Unknown fields in the structure or unsupported right side",
        )
        return shape
