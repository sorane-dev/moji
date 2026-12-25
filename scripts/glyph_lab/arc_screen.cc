// Compare rendering policies for the exact same font at the same
// integer baseline. These runs measure raster effects, not legibility.
#include "compact_geometry.h"
#include "fit_measures.h"
#include <omp.h>
#include <iostream>
using namespace compact;
namespace {
constexpr int sizes[] = {12, 16, 24, 32, 48};
constexpr FT_Int32 modes[] = {FT_LOAD_NO_HINTING, FT_LOAD_FORCE_AUTOHINT,
                              FT_LOAD_FORCE_AUTOHINT | FT_LOAD_TARGET_LIGHT, FT_LOAD_DEFAULT};
constexpr int columns = 1 + std::size(sizes) * std::size(modes);
struct Result {
    uint32_t ink;
    uint16_t dark;
    uint8_t spaces, peak;
};
static_assert(sizeof(Result) == 8);
Result measure(FT_Face f, int gid, int policy, fit::Mask &m) {
    ftcheck(FT_Load_Glyph(f, gid, policy | FT_LOAD_NO_BITMAP | FT_LOAD_RENDER));
    const auto &b = f->glyph->bitmap;
    if (!b.rows || !b.width) return {};
    check(b.pitch == int(b.width) && b.pixel_mode == FT_PIXEL_MODE_GRAY, "expected a gray bitmap");
    m.w = b.width;
    m.h = b.rows;
    m.pixels.assign(b.buffer, b.buffer + m.w * m.h);
    Result r{};
    for (auto p : m.pixels) {
        r.ink += p;
        r.dark += p >= 128;
        r.peak = std::max(p, r.peak);
    }
    r.spaces = fit::count_white(m);
    return r;
}
} // namespace
int main(int argc, char **argv) {
    if (argc < 5) {
        std::cerr << "usage: arc_screen FONT INDEX OUTPUT WEIGHTS...\n";
        return 2;
    }
    int idx = std::stoi(argv[2]), tests = argc - 4;
    Library lib;
    Face meta(lib.lib, argv[1], idx);
    int n = meta.face->num_glyphs;
    vector<Result> rows(size_t(n) * tests * columns);
    double start = omp_get_wtime();
#pragma omp parallel for schedule(dynamic, 1)
    for (int k = 0; k < tests; k++) {
        Library lib;
        int weight = std::stoi(argv[4 + k]);
        Face font(lib.lib, argv[1], idx, weight);
        auto f = font.face;
        fit::Mask m;
        auto sample = [&](int column, int px, FT_Int32 mode) {
            ftcheck(FT_Set_Pixel_Sizes(f, 0, px));
            for (int gid = 0; gid < n; gid++)
                rows[(k * columns + column) * n + gid] = measure(f, gid, mode, m);
        };
        sample(0, 128, FT_LOAD_NO_HINTING);
        int column = 1;
        for (int px : sizes)
            for (auto mode : modes)
                sample(column++, px, mode);
    }
    std::ofstream out;
    out.exceptions(std::ios::failbit | std::ios::badbit);
    out.open(argv[3], std::ios::binary);
    out.write(reinterpret_cast<char *>(rows.data()), rows.size() * sizeof(Result));
    std::cout << n << " glyphs x " << tests << " weights x " << columns << " modes/sizes in "
              << omp_get_wtime() - start << " s\n";
}
