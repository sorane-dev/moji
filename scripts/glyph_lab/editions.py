"""Shared file layout for the fine-grid inference, verification and replay tools."""

PRINT = {
    "print13": "balanced13",
    "print16": "hybrid16",
    "paper13": "sensor13",
    "web16": "knots16",
    "refit16":"sections16",
}
FOLDERS = {
    "dense13": "dense",
    "joint13": "joint",
    "balanced13": "balanced",
    "sensor13": "projection512",
    "font13": "font-projection",
    "spectrum13": "spectrum",
    "canvas16": "canvas",
    "screen16": "iterated",
    "hybrid16": "hybrid",
    "knots16": "knots",
    "sections16":"sections",
    "solid13":"solid13",
    "detail13":"detail13",
    "vertex13":"vertex13",
    "optical13":"optical13",
    "webcut16":"webcut16",
    "pulse16":"pulse16",
    "tuned16":"tuned16",
    **{label: label for label in PRINT},
}
WEB = tuple(k for k in FOLDERS if k.endswith("16"))
DIRECT = ("native13", "series13", "anchor13", *FOLDERS)
DISPLAY = ("display13", "signedDisplay13", "press13", *DIRECT)
