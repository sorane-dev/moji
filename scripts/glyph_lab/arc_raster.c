// Reuse the exact FreeType sampler from the local fit-gap viewer. This
// build also accepts a character sequence and resolves it in one face.
#ifndef FIT_AUTOFIT
#error "build arc_raster.c with FIT_AUTOFIT=1"
#endif
#include "fit_raster.c"

EXPORT(lookup)
unsigned lookup(int slot, unsigned scalar, unsigned selector) {
    if (slot < 0 || slot >= 8 || !slots[slot].face) return 0;
    FT_Face face = slots[slot].face;
    return selector ? FT_Face_GetCharVariantIndex(face, scalar, selector) : FT_Get_Char_Index(face, scalar);
}
