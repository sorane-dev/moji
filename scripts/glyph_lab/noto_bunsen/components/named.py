"""A named right child is a hypothesis. Its identity is not a contour key."""

from dataclasses import dataclass

from noto_parts import check

from .forms import FORMS
from .model import Structure


def ideograph(text):
    return (
        isinstance(text, str)
        and len(text) == 1
        and (
            0x3400 <= ord(text) <= 0x4DBF
            or 0x4E00 <= ord(text) <= 0x9FFF
            or 0x20000 <= ord(text) <= 0x2A6DF
            or 0x2A700 <= ord(text) <= 0x2EE5F
            or 0x2F800 <= ord(text) <= 0x2FA1F
            or 0x30000 <= ord(text) <= 0x3347F
        )
    )


@dataclass(frozen=True)
class Named:
    left: Structure
    right: str
    top: str | None = None

    def __post_init__(self):
        check(
            isinstance(self.left, Structure) and ideograph(self.right),
            "Expected an ideograph on the right",
        )
        check(
            self.top is None or self.top in FORMS.get(self.right, ()),
            "Unsupported right-side form",
        )

    def tree(self):
        tree = self.left.tree()
        node = tree["children"][1]
        node["part"] = self.right
        if self.top:
            node["top"] = self.top
        return tree

    @classmethod
    def parse(cls, value):
        check(
            isinstance(value, dict) and value.get("op") == "⿰",
            "Expected a named left/right structure",
        )
        parts = value.get("children")
        check(
            isinstance(parts, list)
            and len(parts) == 2
            and all(isinstance(p, dict) for p in parts),
            "Expected two children",
        )
        a, b = parts
        candidate = cls(
            Structure(a.get("part"), a.get("head")), b.get("part"), b.get("top")
        )
        check(candidate.tree() == value, "Unexpected data in the named tree")
        return candidate
