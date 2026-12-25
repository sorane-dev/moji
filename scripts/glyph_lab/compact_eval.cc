// Compare two complete variable faces at fixed pixel sizes. A third
// (static) reference may be supplied for Duo. '-' uses the default of
// the old font. '--pair-only' skips the third render for Pan-CJK.
#include "compact_geometry.h"
#include "fit_measures.h"
#include "fit_raster.h"
#include <numeric>
#include <iostream>
#include <omp.h>

using namespace compact;
using namespace fit;
namespace {
void set(FT_Face f, int px, double weight, int hints) {
    if (FT_HAS_MULTIPLE_MASTERS(f)) {
        check(weight >= 1. && weight <= 1000., "invalid wght coordinate");
        FT_Fixed v = std::lround(weight * 65536.);
        ftcheck(FT_Set_Var_Design_Coordinates(f, 1, &v));
    }
    if (hints)
        ftcheck(FT_Set_Pixel_Sizes(f, 0, px));
    else
        ftcheck(fit_size(f, px));
}
void sample(Mask &m, FT_Face f, int gid, int px, int hints) {
    auto flags = FT_LOAD_NO_BITMAP | FT_LOAD_RENDER |
                 (hints == 1   ? FT_LOAD_NO_AUTOHINT
                  : hints == 2 ? FT_LOAD_FORCE_AUTOHINT
                               : FT_LOAD_NO_HINTING);
    ftcheck(FT_Load_Glyph(f, gid, flags));
    auto g = f->glyph;
    auto &b = g->bitmap;
    check(b.pitch == int(b.width) && b.pixel_mode == FT_PIXEL_MODE_GRAY, "pixel mode");
    m.x = g->bitmap_left;
    m.y = top_of_em(px) - g->bitmap_top;
    m.w = int(b.width);
    m.h = int(b.rows);
    if (m.w && m.h)
        m.pixels.assign(b.buffer, b.buffer + m.w * m.h);
    else
        m.pixels.clear();
    m.ink = std::accumulate(m.pixels.begin(), m.pixels.end(), 0u);
    m.counters = count_white(m);
}
struct Stats {
    uint16_t iou[3]; // new / old, new / static, old / static
    uint16_t same;   // byte-exact, including origin and size. bit order as above
    uint32_t ink[3]; // new, old, static
    uint8_t counters[3];
    uint8_t blank;
};
static_assert(sizeof(Stats) == 24);
bool same(const Mask &a, const Mask &b) {
    return a.x == b.x && a.y == b.y && a.w == b.w && a.h == b.h && a.pixels == b.pixels;
}
} // namespace

int main(int argc, char **argv) {
    if (argc < 9) {
        std::cerr << "usage: compact_eval NEW.otc OLD.otc REF.ttf|-|--pair-only FACE PX HINTS OUTPUT WEIGHTS...\n";
        return 2;
    }
    int index = std::stoi(argv[4]), px = std::stoi(argv[5]), hints = std::stoi(argv[6]);
    const bool pair_only = std::string(argv[3]) == "--pair-only";
    const bool ref = !pair_only && std::string(argv[3]) != "-";
    Library init;
    Face first(init.lib, argv[1], index);
    const int count = first.face->num_glyphs;
    const int tests = argc - 8;
    vector<Stats> output(size_t(count) * tests);
    double start = omp_get_wtime();
#pragma omp parallel
    {
        Library lib;
        Face newfont(lib.lib, argv[1], index), old(lib.lib, argv[2], index),
            original(lib.lib, ref ? argv[3] : argv[2], ref ? 0 : index);
        check(old.face->num_glyphs == count && original.face->num_glyphs == count, "different glyph counts");
        Mask a{}, b{}, c{};
        set(original.face, px, 400, hints);
#pragma omp for schedule(dynamic, 1)
        for (int j = 0; j < tests; j++) {
            double w = std::stod(argv[8 + j]);
            set(newfont.face, px, w, hints);
            set(old.face, px, w, hints);
            for (int i = 0; i < count; i++) {
                sample(a, newfont.face, i, px, hints);
                sample(b, old.face, i, px, hints);
                if (pair_only) {
                    output[j * count + i] = {{overlap(a, b), 0, 0}, uint16_t(same(a, b)),
                                             {a.ink, b.ink, 0}, {a.counters, b.counters, 0},
                                             uint8_t((!a.ink) + 2 * (!b.ink) + 4)};
                    continue;
                }
                sample(c, original.face, i, px, hints);
                output[j * count + i] = {{overlap(a, b), overlap(a, c), overlap(b, c)},
                                         uint16_t(same(a, b) + 2 * same(a, c) + 4 * same(b, c)),
                                         {a.ink, b.ink, c.ink},
                                         {a.counters, b.counters, c.counters},
                                         uint8_t((!a.ink) + 2 * (!b.ink) + 4 * (!c.ink))};
            }
        }
    }
    std::ofstream out;
    out.exceptions(std::ios::failbit | std::ios::badbit);
    out.open(argv[7], std::ios::binary);
    out.write(reinterpret_cast<const char *>(output.data()), output.size() * sizeof(Stats));
    out.close();
    std::cout << argv[7] << " " << count << " glyphs x " << tests << " " << omp_get_wtime() - start << " s\n";
}
