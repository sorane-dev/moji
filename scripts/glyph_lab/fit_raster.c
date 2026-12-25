// Browser counterpart of fit_axis.cc. The host supplies the bytes of an
// unmodified release file on demand. No charmap lookup or font fallback.
#include "fit_raster.h"
#include FT_MULTIPLE_MASTERS_H

#define EXPORT(name) __attribute__((export_name(#name)))
__attribute__((import_module("fit"), import_name("read"))) extern unsigned
read_release(int file, unsigned offset, unsigned count, void *buf);

typedef struct {
    FT_Face face;
    FT_StreamRec stream;
    int variable, px, weight, compact, instructions;
} Input;

FT_Error FT_Stream_Open(FT_Stream stream, const char *path) {
    (void)stream;
    (void)path;
    return FT_Err_Cannot_Open_Resource;
}

static FT_Library lib;
static Input slots[8];
static int result[7];

static unsigned long fetch(FT_Stream stream, unsigned long offset, unsigned char *buffer,
                           unsigned long count) {
    if (!count) return offset > stream->size;
    if (offset >= stream->size || count > stream->size - offset) return 0;
    return read_release((int)stream->descriptor.value, offset, count, buffer);
}

EXPORT(open_face)
int open_face(int slot, int file, unsigned size, int index, int variable) {
    if (slot < 0 || slot >= 8 || !size) return -1;
    if (!lib && FT_Init_FreeType(&lib)) return -2;
    Input *in = slots + slot;
    if (in->face) FT_Done_Face(in->face);
    *in = (Input){0};
    in->stream.size = size;
    in->stream.descriptor.value = file;
    in->stream.read = fetch;
    FT_Open_Args args = {0};
    args.flags = FT_OPEN_STREAM;
    args.stream = &in->stream;
    FT_Error err = FT_Open_Face(lib, &args, index, &in->face);
    if (err) {
        in->face = NULL;
        return -1000 - err;
    }
    in->variable = variable & 1;
    in->compact = variable & 2;
    in->instructions = variable & 4;
#ifdef FIT_AUTOFIT
    if (variable & 8) in->instructions = -1;
    if (variable & 16) in->instructions = -2;
#endif
    return (int)in->face->num_glyphs;
}

EXPORT(draw)
int *draw(int slot, unsigned gid, int w, int px) {
#ifdef FIT_AUTOFIT
    if (slot < 0 || slot >= 8 || px < 10 || px > 128 || w < 300 || w > 700) return NULL;
#else
    if (slot < 0 || slot >= 8 || (px != 16 && px != 24 && px != 32 && px != 128) || w < 300 || w > 700)
        return NULL;
#endif
    Input *in = slots + slot;
    if (!in->face) return NULL;
    if (in->variable && in->weight != w) {
        FT_Fixed v = w * 65536;
        if (FT_Set_Var_Design_Coordinates(in->face, 1, &v)) return NULL;
        in->weight = w;
        in->px = 0;
    }
    if (in->px != px) {
        if (in->compact ? FT_Set_Pixel_Sizes(in->face, 0, px) : fit_size(in->face, px)) return NULL;
        in->px = px;
    }
    if (fit_render(in->face, gid, in->instructions)) return NULL;
    FT_GlyphSlot g = in->face->glyph;
    result[0] = (int)(uintptr_t)g->bitmap.buffer;
    result[1] = (int)g->bitmap.width;
    result[2] = (int)g->bitmap.rows;
    result[3] = g->bitmap_left;
    result[4] = top_of_em(px) - g->bitmap_top;
    result[5] = (int)g->advance.x;
    result[6] = (int)g->advance.y;
    return result;
}
