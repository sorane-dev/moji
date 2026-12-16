"""Linux Cairo FT backend with explicitly selected hinting, in grayscale."""

import ctypes as ct
from ctypes.util import find_library
import json

import freetype as ft
import numpy as np
from PIL import Image

from .hint_read import HOME, METHODS, SIZES, paths
from .hint_browser import PRINT, SIDE

LIB = ct.CDLL(find_library("cairo"))
P = ct.c_void_p
Int = ct.c_int
D = ct.c_double
C = ct.c_char_p


def api(name, result, *args):
    f = getattr(LIB, "cairo_" + name)
    f.argtypes = args
    f.restype = result
    return f


def raster(face, style):
    width = len(PRINT) * SIDE
    height = len(SIZES) * SIDE
    img = np.zeros((height, width), dtype=np.uint8)
    target = api("image_surface_create_for_data", P, P, Int, Int, Int, Int)(
        img.ctypes.data, 2, width, height, width
    )
    cr = api("create", P, P)(target)
    font = api("ft_font_face_create_for_ft_face", P, P, Int)(face._FT_Face, ft.FT_LOAD_NO_AUTOHINT)
    opts = api("font_options_create", P)()
    try:
        api("font_options_set_hint_style", None, P, Int)(opts, style)
        api("font_options_set_antialias", None, P, Int)(opts, 2)
        api("set_font_options", None, P, P)(cr, opts)
        api("set_font_face", None, P, P)(cr, font)
        api("set_source_rgba", None, P, D, D, D, D)(cr, 0.0, 0.0, 0.0, 1.0)
        for j, ppem in enumerate(SIZES):
            api("set_font_size", None, P, D)(cr, float(ppem))
            for i, c in enumerate(PRINT):
                api("move_to", None, P, D, D)(cr, float(i * SIDE + 6), float(j * SIDE + 22))
                api("show_text", None, P, C)(cr, c.encode())
        api("surface_flush", None, P)(target)
        assert api("status", Int, P)(cr) == 0 and api("surface_status", Int, P)(target) == 0
    finally:
        api("destroy", None, P)(cr)
        api("font_face_destroy", None, P)(font)
        api("surface_destroy", None, P)(target)
        api("font_options_destroy", None, P)(opts)
    return img


def run():
    # Cairo's FT backend needs the same dynamically linked FT as this process.
    if "/" in ft.raw._lib._name:
        raise RuntimeError("use the system FreeType with freetype-py")
    keep = []
    for label in ["regular", "gothic"]:
        out = HOME / label / "browser"
        out.mkdir(exist_ok=True)
        faces = [ft.Face(str(src)) for src in paths(label)]
        keep.extend(faces)
        log = dict(
            cairo=api("version_string", C)().decode(),
            freetype=ft.version(),
            methods=METHODS,
            text=PRINT,
            sizes=SIZES,
            autohinter=False,
        )
        for style, mode in ((1, "none"), (4, "full")):
            result = []
            for name, face in zip(METHODS, faces, strict=True):
                image = raster(face, style)
                Image.fromarray(255 - image).save(out / f"cairo-{mode}-{name}.png")
                result.append(image)
            items = (
                np.stack(result)
                .reshape(len(METHODS), len(SIZES), SIDE, len(PRINT), SIDE)
                .transpose(0, 1, 3, 2, 4)
            )
            assert (items.max(axis=(3, 4)) > 35).all()
            gap = np.abs(items.astype(int) - items[:1])
            log[mode] = dict(
                changed=(gap.sum(axis=(3, 4)) > 0).sum(axis=(1, 2)).tolist(),
                max=gap.max(axis=(1, 2, 3, 4)).tolist(),
                grid=gap.sum(axis=(3, 4)).tolist(),
            )
            print(label, mode, log[mode]["changed"], log[mode]["max"], flush=True)
        (HOME / label / "os.json").write_text(json.dumps(log, ensure_ascii=False) + "\n")
    # Release Cairo's cached scaled fonts while the FT faces are alive.
    api("debug_reset_static_data", None)()


if __name__ == "__main__":
    run()
