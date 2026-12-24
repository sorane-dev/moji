// FreeType sampling shared by the native index builder and the browser.
#ifndef BUNSEN_FIT_RASTER_H
#define BUNSEN_FIT_RASTER_H
#include <ft2build.h>
#include FT_FREETYPE_H
#include <stdint.h>

// Same fractional origin as outline.set_origin and pan_trace.mask.
// Supported audit sizes use a common ascent of 0.88em. Both fractions
// can be represented without floating point ambiguity in 26.6 units.
static int top_of_em(int px) {
    return (88 * px + 50) / 100;
}

static FT_Error fit_size(FT_Face face, int px) {
    FT_Error err = FT_Set_Pixel_Sizes(face, 0, (FT_UInt)px);
    if (err) return err;
    int d = (top_of_em(px) * 100 - 88 * px) * 64;
    FT_Vector offset = {0, (d + (d < 0 ? -50 : 50)) / 100};
    FT_Set_Transform(face, NULL, &offset);
    return 0;
}

static inline FT_Error fit_render(FT_Face face, uint32_t gid, int instructions) {
    if (!gid || gid >= (uint32_t)face->num_glyphs) return FT_Err_Invalid_Glyph_Index;
    FT_Int32 mode = instructions ? FT_LOAD_NO_AUTOHINT : FT_LOAD_NO_HINTING;
#ifdef FIT_AUTOFIT
    if (instructions < 0) mode = FT_LOAD_FORCE_AUTOHINT;
    if (instructions == -2) mode |= FT_LOAD_TARGET_LIGHT;
#endif
    FT_Error err = FT_Load_Glyph(face, gid, mode | FT_LOAD_NO_BITMAP | FT_LOAD_RENDER);
    if (err) return err;
    FT_Bitmap *b = &face->glyph->bitmap;
    if (!b->width || !b->rows || b->pitch != (int)b->width || b->pixel_mode != FT_PIXEL_MODE_GRAY)
        return FT_Err_Invalid_Glyph_Format;
    return 0;
}
#endif
