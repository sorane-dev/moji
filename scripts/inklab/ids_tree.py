"""Symbolic IDS trees. No coordinates, stroke dictionary or font renderer.

A token such as {12} is an exact local identifier in BabelStone IDS.TXT.
It is not a character code, an approximate substitute, or a wildcard.
"""

from functools import lru_cache
import re

BINARY = "⿰⿱⿴⿵⿶⿷⿸⿹⿺⿻⿼⿽㇯"
UNARY = "⿾⿿〾"
TRIPLE = "⿲⿳"
OPS = BINARY + TRIPLE + UNARY
ARITY = {**dict.fromkeys(BINARY, 2), **dict.fromkeys(TRIPLE, 3), **dict.fromkeys(UNARY, 1)}
PART = re.compile(r"\{[1-9][0-9]{0,2}\}|[^{\s}]")
SLOTS = [(k, j) for k in OPS for j in range(ARITY[k])]


def parse(text):
    if not isinstance(text, str) or not text or len(text) > 256:
        raise ValueError("式の長さが範囲外です")
    bits = PART.findall(text)
    if "".join(bits) != text:
        raise ValueError("部品の記号が不正です")

    def read(pos, depth):
        if depth > 24:
            raise ValueError("部品の階層が深すぎます")
        if pos >= len(bits):
            raise ValueError("式に部品が足りません")
        c = bits[pos]
        pos += 1
        if c not in ARITY:
            return c, pos
        xs = []
        for _ in range(ARITY[c]):
            part, pos = read(pos, depth + 1)
            xs.append(part)
        return (c, tuple(xs)), pos

    t, n = read(0, 0)
    if n != len(bits):
        raise ValueError("式の末尾に余分な部品があります")
    return t


def write(node):
    if isinstance(node, str):
        return node
    return node[0] + "".join(write(x) for x in node[1])


def leaves(node):
    if isinstance(node, str):
        yield node
    else:
        for child in node[1]:
            yield from leaves(child)


def height(node):
    if isinstance(node, str):
        return 0
    return 1 + max(height(x) for x in node[1])


class Lexis:
    def __init__(self, path):
        self.entries = {}
        self.japan = set()
        for row in path.read_text(encoding="utf-8-sig").splitlines():
            if not row.startswith("U+"):
                continue
            uid, c, *items = row.split("\t")
            if ord(c) != int(uid[2:], 16):
                raise ValueError("IDS table damaged")
            preferred = [v for v in items if "J" in v.partition("$")[2]]
            value = (preferred or items)[0].removeprefix("^").partition("$")[0]
            if "？" in value:
                continue
            tree = parse(value)
            assert write(tree) == value
            if preferred:
                self.japan.add(c)
            self.entries[c] = tree

    def one(self, c):
        recipe = self.entries.get(c, c) if isinstance(c, str) else c
        return recipe if not isinstance(recipe, str) else c

    @lru_cache(maxsize=160000)
    def canonical(self, node, depth=14):
        if depth <= 0:
            return write(node)
        x = self.one(node)
        if isinstance(x, str):
            return x
        return x[0] + "".join(self.canonical(q, depth - 1) for q in x[1])

    def expand(self, node, depth=1):
        if not depth:
            return node
        x = self.one(node)
        if isinstance(x, str):
            return x
        return x[0], tuple(self.expand(a, depth - 1) for a in x[1])

    def query(self, word):
        tree = self.one(parse(word))
        if isinstance(tree, str):
            raise ValueError("構成が指定されていません　" + word)
        if "？" in leaves(tree):
            raise ValueError("不明な部品は展開できません")
        return tree
