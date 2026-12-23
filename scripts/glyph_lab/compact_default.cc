// FreeType can round coordinates differently when given an explicit
// (default) weight. Check both code paths against the original outlines.
#include "compact_geometry.h"
#include "fit_raster.h"
#include <cstring>
#include <iostream>
#include <omp.h>

using namespace compact;

namespace {
bool same(FT_GlyphSlot a, FT_GlyphSlot b) {
    const auto &x = a->bitmap;
    const auto &y = b->bitmap;
    return a->bitmap_left == b->bitmap_left && a->bitmap_top == b->bitmap_top && x.width == y.width &&
           x.rows == y.rows && x.pitch == y.pitch && x.pitch >= 0 &&
           (!x.rows || !x.pitch || !std::memcmp(x.buffer, y.buffer, x.rows * x.pitch));
}
long delta(FT_GlyphSlot a, FT_GlyphSlot b) {
    const auto &x = a->outline;
    const auto &y = b->outline;
    check(x.n_points == y.n_points && x.n_contours == y.n_contours, "outline size");
    long result = 0;
    for (int j = 0; j < x.n_points; j++) {
        check(x.tags[j] == y.tags[j], "point type");
        result = std::max(
            {result, std::labs(x.points[j].x - y.points[j].x), std::labs(x.points[j].y - y.points[j].y)});
    }
    return result;
}
} // namespace

int main(int argc, char **argv) {
    if (argc < 5) {
        std::cerr << "usage: compact_default VARIABLE.otc SOURCE.ttf FACE PX...\n";
        return 2;
    }
    const int index = std::stoi(argv[3]);
    std::cout
        << "px\tvisible\tdefault_rasters_changed\texplicit_rasters_changed\tdefault_26_6\texplicit_26_6\n";
    for (int t = 4; t < argc; t++) {
        int px = std::stoi(argv[t]);
        long a = 0, b = 0;
        int n = 0, e = 0, r = 0;
#pragma omp parallel reduction(max : a, b) reduction(+ : n, e, r)
        {
            Library lib;
            Face src(lib.lib, argv[2], 0), plain(lib.lib, argv[1], index),
                chosen(lib.lib, argv[1], index, 400);
            for (FT_Face f : {src.face, plain.face, chosen.face})
                ftcheck(fit_size(f, px));
#pragma omp for schedule(static)
            for (int i = 1; i < src.face->num_glyphs; i++) {
                for (FT_Face f : {src.face, plain.face, chosen.face})
                    ftcheck(FT_Load_Glyph(f, i, FT_LOAD_NO_HINTING | FT_LOAD_NO_BITMAP | FT_LOAD_RENDER));
                auto orig = src.face->glyph;
                if (!orig->outline.n_points || (index == 1 && i == 1)) continue; // space
                ++n;
                a = std::max(a, delta(orig, plain.face->glyph));
                b = std::max(b, delta(orig, chosen.face->glyph));
                r += !same(orig, plain.face->glyph);
                e += !same(orig, chosen.face->glyph);
            }
        }
        std::cout << px << "\t" << n << "\t" << r << "\t" << e << "\t" << a << "\t" << b << std::endl;
        check(!a && !r && b <= 1, "unexpected rounding difference");
    }
}
