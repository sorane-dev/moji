// For pairs that share a Unicode base but use different glyph IDs,
// compare coverages at the real origin. Never re-center the glyphs.
#include "compact_geometry.h"
#include <iostream>
#include <omp.h>
#include <string>
using namespace compact;
namespace {
struct Pixels {
    int x = 0, y = 0, w = 0, h = 0;
    vector<uint8_t> data;
    void load(FT_Face f, int id, int flags) {
        ftcheck(FT_Load_Glyph(f, id, flags | FT_LOAD_NO_BITMAP | FT_LOAD_RENDER));
        auto slot = f->glyph;
        const auto &b = slot->bitmap;
        check(b.width && b.rows && b.pitch == int(b.width) && b.pixel_mode == FT_PIXEL_MODE_GRAY,
              "empty variant");
        w = b.width;
        h = b.rows;
        x = slot->bitmap_left;
        y = -slot->bitmap_top;
        data.assign(b.buffer, b.buffer + w * h);
    }
    int at(int i, int j) const {
        return i >= x && j >= y && i < x + w && j < y + h ? data[(j - y) * w + i - x] : 0;
    }
};
struct Stats {
    uint32_t sum = 0, binary = 0, peak = 0;
};
static_assert(sizeof(Stats) == 12);
Stats compare(const Pixels &a, const Pixels &b) {
    Stats out;
    int right = std::max(a.x + a.w, b.x + b.w), bottom = std::max(a.y + a.h, b.y + b.h);
    for (int y = std::min(a.y, b.y); y < bottom; ++y)
        for (int x = std::min(a.x, b.x); x < right; ++x) {
            int u = a.at(x, y), v = b.at(x, y);
            unsigned d = unsigned(std::abs(u - v));
            out.sum += d;
            out.binary += (u >= 128) != (v >= 128);
            out.peak = std::max(out.peak, d);
        }
    return out;
}
struct Pair {
    int left, right;
};
constexpr int policies[] = {FT_LOAD_NO_HINTING, FT_LOAD_FORCE_AUTOHINT,
                            FT_LOAD_FORCE_AUTOHINT | FT_LOAD_TARGET_LIGHT, FT_LOAD_NO_AUTOHINT};
} // namespace
int main(int argc, char **argv) {
    if (argc == 2 && std::string(argv[1]) == "--freetype-version") {
        Library lib;
        FT_Int major, minor, patch;
        FT_Library_Version(lib.lib, &major, &minor, &patch);
        std::cout << major << "." << minor << "." << patch << "\n";
        return 0;
    }
    if (argc != 5) {
        std::cerr << "usage: arc_variants FONT GID_PAIRS CONDITIONS OUTPUT.bin\n";
        return 2;
    }
    Library lib;
    Face meta(lib.lib, argv[1], 0);
    int n = meta.face->num_glyphs;
    vector<Pair> pairs;
    std::ifstream roster(argv[2]);
    int a, b;
    while (roster >> a >> b) {
        check(a > 0 && a < b && b < n, "invalid pair");
        pairs.push_back({a, b});
    }
    check(roster.eof() && !pairs.empty(), "invalid roster");
    struct Condition {
        int weight, px, method;
    };
    vector<Condition> jobs;
    std::ifstream input(argv[3]);
    int mode;
    while (input >> a >> b >> mode) {
        check(a >= 300 && a <= 700 && b >= 8 && b <= 256 && mode >= 0 && mode < int(std::size(policies)),
              "invalid condition");
        jobs.push_back({a, b, mode});
    }
    check(input.eof() && !jobs.empty(), "missing conditions");
    vector<Stats> output(pairs.size() * jobs.size());
    double t = omp_get_wtime();
#pragma omp parallel for schedule(dynamic, 1)
    for (int j = 0; j < int(jobs.size()); j++) {
        auto settings = jobs[j];
        Library library;
        Face face(library.lib, argv[1], 0, settings.weight);
        ftcheck(FT_Set_Pixel_Sizes(face.face, 0, settings.px));
        // GID pairs are sorted. Reuse the left raster within a row.
        Pixels x, y;
        int previous = -1;
        for (size_t i = 0; i < pairs.size(); ++i) {
            auto p = pairs[i];
            if (previous != p.left) x.load(face.face, p.left, policies[settings.method]);
            previous = p.left;
            y.load(face.face, p.right, policies[settings.method]);
            output[j * pairs.size() + i] = compare(x, y);
        }
    }
    std::ofstream file;
    file.exceptions(std::ios::badbit | std::ios::failbit);
    file.open(argv[4], std::ios::binary);
    file.write(reinterpret_cast<const char *>(output.data()), output.size() * sizeof(Stats));
    file.close();
    std::cout << pairs.size() << " pairs x " << jobs.size() << " conditions in " << omp_get_wtime() - t
              << " s\n";
}
