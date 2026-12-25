// Can optical weight adjustments help applications without explicit
// hint controls? Keep the reference at Regular and count both missed
// and extra enclosed areas. Sample the placement on the pixel grid too.
#include "arc_counters.h"
#include <iostream>
#include <memory>
#include <numeric>
#include <omp.h>

using namespace arc_counters;
namespace {
struct Condition {
    int weight, flags;
    const char *mode;
};
constexpr Condition cases[] = {
    {300, FT_LOAD_NO_HINTING, "none"},       {350, FT_LOAD_NO_HINTING, "none"},
    {400, FT_LOAD_NO_HINTING, "none"},       {425, FT_LOAD_NO_HINTING, "none"},
    {450, FT_LOAD_NO_HINTING, "none"},       {475, FT_LOAD_NO_HINTING, "none"},
    {500, FT_LOAD_NO_HINTING, "none"},       {550, FT_LOAD_NO_HINTING, "none"},
    {600, FT_LOAD_NO_HINTING, "none"},       {700, FT_LOAD_NO_HINTING, "none"},
    {400, FT_LOAD_FORCE_AUTOHINT, "normal"}, {400, FT_LOAD_FORCE_AUTOHINT | FT_LOAD_TARGET_LIGHT, "light"},
    {400, FT_LOAD_NO_AUTOHINT, "native"}};
constexpr int ref = 192;
constexpr int sizes[] = {12, 16, 24, 32, 48};
constexpr int thresholds[] = {96, 128, 160};
constexpr int placements = 4;
constexpr int columns = std::size(cases) * std::size(sizes) * std::size(thresholds) * placements;
struct Counts {
    int64_t n = 0, ref = 0, seen = 0, match = 0, ink = 0, off = 0;
    Counts &operator+=(const Counts &r) {
        n += r.n;
        ref += r.ref;
        seen += r.seen;
        match += r.match;
        ink += r.ink;
        off += r.off;
        return *this;
    }
};
int draw(FT_Face f, int gid, int flags) {
    ftcheck(FT_Load_Glyph(f, gid, flags | FT_LOAD_NO_BITMAP | FT_LOAD_RENDER));
    const auto &b = f->glyph->bitmap;
    if (!b.width || !b.rows) return 0;
    check(int(b.width) == b.pitch && b.pixel_mode == FT_PIXEL_MODE_GRAY, "not grayscale");
    return std::accumulate(b.buffer, b.buffer + b.width * b.rows, 0);
}
void segment(Map &a, FT_Face f, int level) {
    const auto &g = f->glyph;
    const auto &b = g->bitmap;
    a.segment(b.buffer, b.width, b.rows, b.pitch, g->bitmap_left, -g->bitmap_top, level);
}
void shift(Map &out, const Map &original, int x, int y) {
    out.areas = original.areas;
    out.spans = original.spans;
    for (auto &s : out.spans) {
        s.x0 += x;
        s.x1 += x;
        s.y -= y;
    }
}
} // namespace
int main(int argc, char **argv) {
    if (argc != 4) {
        std::cerr << "usage: arc_ppem FONT FACE OUT.tsv\n";
        return 2;
    }
    const int face = std::stoi(argv[2]);
    Library lib;
    Face meta(lib.lib, argv[1], face);
    int n = meta.face->num_glyphs;
    check(n > 1 && n <= 65535, "wrong font");
    array<Counts, columns> totals{};
    double start = omp_get_wtime();
#pragma omp parallel
    {
        Library library;
        Face baseline(library.lib, argv[1], face, 400);
        auto root = baseline.face;
        ftcheck(FT_Set_Pixel_Sizes(root, 0, ref));
        array<std::unique_ptr<Face>, std::size(cases)> fonts;
        for (size_t k = 0; k < fonts.size(); k++) {
            fonts[k] = std::make_unique<Face>(library.lib, argv[1], face, cases[k].weight);
        }
        array<Counts, columns> rows{};
        array<Map, std::size(thresholds)> source;
        Map aligned, actual;
        Compare compare;
#pragma omp for schedule(dynamic, 16)
        for (int gid = 1; gid < n; gid++) {
            if (!draw(root, gid, FT_LOAD_NO_HINTING)) continue;
            for (size_t t = 0; t < source.size(); t++)
                segment(source[t], root, thresholds[t]);
            int pos = 0;
            for (size_t i = 0; i < fonts.size(); i++) {
                auto f = fonts[i]->face;
                for (int px : sizes) {
                    const int scale = ref / px;
                    check(ref % (px * 2) == 0, "nonintegral shift");
                    ftcheck(FT_Set_Pixel_Sizes(f, 0, px));
                    for (int j = 0; j < placements; j++) {
                        FT_Vector translation{(j & 1) * 32, (j >> 1) * 32};
                        FT_Set_Transform(f, nullptr, &translation);
                        int ink = draw(f, gid, cases[i].flags);
                        check(ink > 0, "blank sample");
                        for (size_t t = 0; t < source.size(); t++) {
                            segment(actual, f, thresholds[t]);
                            shift(aligned, source[t], int(translation.x) * scale / 64,
                                  int(translation.y) * scale / 64);
                            Match hit = compare.run(aligned, actual, scale);
                            bool mismatch = hit.original != hit.matched || hit.observed != hit.matched;
                            rows[pos++] +=
                                Counts{1, hit.original, hit.observed, hit.matched, ink, int(mismatch)};
                        }
                    }
                }
            }
            check(pos == columns, "incomplete experiment");
        }
#pragma omp critical
        for (int i = 0; i < columns; i++)
            totals[i] += rows[i];
    }
    std::ofstream out;
    out.exceptions(std::ios::badbit | std::ios::failbit);
    out.open(argv[3]);
    out << "weight\tmode\tpx\tx64\ty64\tcutoff\tglyphs\tref\tseen\tmatch\tink\tchanged\n";
    int pos = 0;
    for (auto c : cases)
        for (int px : sizes)
            for (int j = 0; j < placements; j++)
                for (auto t : thresholds) {
                    const auto &a = totals[pos++];
                    out << c.weight << '\t' << c.mode << '\t' << px << '\t' << (j & 1) * 32 << '\t'
                        << (j >> 1) * 32 << '\t' << t << '\t' << a.n << '\t' << a.ref << '\t' << a.seen
                        << '\t' << a.match << '\t' << a.ink << '\t' << a.off << '\n';
                }
    std::cout << totals[0].n << " glyphs x " << columns << " conditions in " << omp_get_wtime() - start
              << " s\n";
}
