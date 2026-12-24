// Cross-size white-component correspondence at the actual baseline.
#include "arc_counters.h"
#include <iostream>
#include <omp.h>
using namespace arc_counters;
namespace {
constexpr int ref = 192;
constexpr int sizes[] = {12, 16, 24, 32, 48, 64, 96};
constexpr int modes[] = {FT_LOAD_NO_HINTING, FT_LOAD_FORCE_AUTOHINT,
                         FT_LOAD_FORCE_AUTOHINT | FT_LOAD_TARGET_LIGHT, FT_LOAD_DEFAULT};
constexpr int columns = std::size(sizes) * std::size(modes);
struct Item {
    int visible = 0;
    array<Match, columns> values{};
};
} // namespace
int main(int argc, char **argv) {
    if (argc != 6) {
        std::cerr << "usage: arc_counters FONT FACE WEIGHT_OR_0_FOR_DEFAULT THRESHOLD OUTPUT.tsv\n";
        return 2;
    }
    int index = std::stoi(argv[2]), weight = std::stoi(argv[3]), threshold = std::stoi(argv[4]);
    check(threshold > 0 && threshold < 256, "bad threshold");
    Library lib;
    Face meta(lib.lib, argv[1], index);
    int n = meta.face->num_glyphs;
    vector<Item> rows(n);
    double start = omp_get_wtime();
#pragma omp parallel
    {
        Library lib;
        Face input(lib.lib, argv[1], index, weight);
        auto f = input.face;
        Map reference, actual;
        Compare compare;
#pragma omp for schedule(dynamic, 32)
        for (int gid = 1; gid < n; gid++) {
            auto &row = rows[gid];
            ftcheck(FT_Set_Pixel_Sizes(f, 0, ref));
            row.visible = reference.load(f, gid, FT_LOAD_NO_HINTING, threshold);
            if (!row.visible) continue;
            int col = 0;
            for (int px : sizes) {
                check(ref % px == 0, "non-integer scale");
                ftcheck(FT_Set_Pixel_Sizes(f, 0, px));
                for (int mode : modes) {
                    actual.load(f, gid, mode, threshold);
                    row.values[col++] = compare.run(reference, actual, ref / px);
                }
            }
        }
    }
    std::ofstream out;
    out.exceptions(std::ios::failbit | std::ios::badbit);
    out.open(argv[5]);
    out << "gid";
    for (int px : sizes)
        for (auto name : {"none", "normal", "light", "default"})
            for (auto field : {"ref", "seen", "match", "large", "largeMatch"})
                out << "\t" << px << "_" << name << "_" << field;
    out << "\n";
    int visible = 0;
    for (int i = 1; i < n; i++)
        if (rows[i].visible) {
            ++visible;
            out << i;
            for (const auto &a : rows[i].values)
                out << '\t' << a.original << '\t' << a.observed << '\t' << a.matched << '\t' << a.large
                    << '\t' << a.large_matched;
            out << "\n";
        }
    std::cout << visible << " glyphs x " << columns << " renderings in " << omp_get_wtime() - start << " s\n";
}
