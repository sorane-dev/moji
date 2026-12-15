"""Non-interpolable static weight pairs. Families and letters are held apart."""

from collections import defaultdict
from print_data import REF, KREF, KTRAIN, KTEST, KVAL, indices, coverage
from sources import CHARS, FACES

NAMES = FACES["content"] + FACES["train"] + FACES["test"]
SUPPORT = REF + KREF
FOUR = "ウへきル"
SETS = dict(
    train=[
        "NotoSansCJK",
        "NotoSerifCJK",
        "ShipporiMincho",
        "KiwiMaru",
        "ZenKakuGothicNew",
        "ZenOldMincho",
        "ZenMaruGothic",
    ],
    val=["KaiseiHarunoUmi", "KaiseiOpti", "MPLUS1p"],
    test=["BIZUDMincho", "BIZUDGothic", "KleeOne"],
)
CUTS = defaultdict(list)
for key in NAMES:
    CUTS[key.partition("-")[0]].append(key)


def family(name):
    main = name + "-Regular"
    assert main in CUTS[name]
    return [main] + [x for x in CUTS[name] if x != main]


def letters(split):
    # Reference kana are reserved across the trials.
    remove = set(FOUR + SUPPORT)
    if split == "train":
        seq = CHARS["train"] + KTRAIN
    elif split == "val":
        seq = CHARS["val"] + KVAL
    else:
        seq = CHARS["test"] + KTEST
    return "".join(c for c in seq if c not in remove)


def subset(root, group):
    (split,) = [k for k, v in SETS.items() if group in v]
    faces = family(group)
    good = coverage(root, faces).all(0)
    text = letters(split)
    return "".join(c for c, k in zip(text, indices(text), strict=True) if good[k])
