// Measure the published variable faces on their actual pixel grids.
// Writes fixed-size little-endian rows. No system font lookup or fallback.
#include "fit_raster.h"
#include "fit_measures.h"
#include FT_MULTIPLE_MASTERS_H
#include <algorithm>
#include <array>
#include <chrono>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <filesystem>
#include <fstream>
#include <numeric>
#include <stdexcept>
#include <vector>
#include <omp.h>

namespace fs = std::filesystem;
namespace {
using namespace fit;
struct Mapping {
    int group, duo, pan;
};

void check(FT_Error error) {
    if (error) throw std::runtime_error("FreeType " + std::to_string(error));
}

struct Reader {
    FT_Library lib{};
    FT_Face face[4][2]{};
    int size;
    bool compact;
    explicit Reader(const fs::path &fonts, int px, bool release) : size(px), compact(release) {
        check(FT_Init_FreeType(&lib));
        for (int group : {0, 1}) {
            auto ttf = fonts / (group ? "acgjm.ttf" : "ipamjm.ttf");
            check(FT_New_Face(lib, ttf.c_str(), 0, &face[0][group]));
            for (int slot : {1, 2, 3}) {
                if (!compact && group == 1 && slot == 2) continue; // GJ is identical in both releases.
                const char *name = compact ? (slot == 1   ? "compact.otc"
                                              : slot == 2 ? "duo.otc"
                                                          : "screen.otc")
                                           : (slot == 1   ? "duo.otc"
                                              : slot == 2 ? "pan.otc"
                                                          : "prior.otc");
                auto path = fonts / name;
                check(FT_New_Face(lib, path.c_str(), group, &face[slot][group]));
            }
        }
    }
    void weight(int w) {
        FT_Fixed v = FT_Fixed(w) * 65536;
        for (int i = 0; i < 4; ++i)
            for (FT_Face f : face[i])
                if (f) {
                    if (i) check(FT_Set_Var_Design_Coordinates(f, 1, &v));
                    if (compact)
                        check(FT_Set_Pixel_Sizes(f, 0, size));
                    else
                        check(fit_size(f, size));
                }
    }
    ~Reader() { FT_Done_FreeType(lib); }
    void read(Mask &m, Mapping pair, int slot) const {
        unsigned gid = slot < 2 ? pair.duo : pair.pan;
        if (!gid) {
            m.ink = 0;
            return;
        }
        auto f = face[slot][pair.group];
        auto error = fit_render(f, gid, compact && slot == 3);
        if (error) {
            std::fprintf(stderr, "Failed glyph %u slot %d group %d size %d\n", gid, slot, pair.group, size);
            check(error);
        }
        const auto &b = f->glyph->bitmap;
        m.x = f->glyph->bitmap_left;
        m.y = top_of_em(size) - f->glyph->bitmap_top;
        m.w = int(b.width);
        m.h = int(b.rows);
        m.pixels.assign(b.buffer, b.buffer + m.w * m.h);
        m.ink = std::accumulate(m.pixels.begin(), m.pixels.end(), 0u);
        if (!m.ink) throw std::runtime_error("no ink in visible glyph " + std::to_string(gid));
        m.counters = count_white(m);
    }
};

// Slots 0..8 are gray IoU. The three non-reference faces each have a
// self-comparison to 400 as well as comparisons to the original and peers.
struct Record {
    uint16_t score[9];
    uint16_t area[4]; // proportion of em square in 1/32768
    Byte holes[4];
};
static_assert(sizeof(Record) == 30);
using Four = std::array<Mask, 4>;

Record measure(const Four &base, const Four &live, bool shared, int px) {
    const auto &r = base[0], &d = live[1], &k = live[shared ? 1 : 2], &p = live[3];
    Record val = {{overlap(d, r), overlap(k, r), overlap(p, r), overlap(d, k), overlap(k, p), overlap(d, p),
                   overlap(d, base[1]), overlap(k, base[shared ? 1 : 2]), overlap(p, base[3])},
                  {},
                  {}};
    int i = 0;
    for (const Mask *m : {&r, &d, &k, &p}) {
        const auto scaled = (uint64_t(m->ink) * 32768 + 255 * px * px / 2) / (255 * px * px);
        if (scaled >= missing) throw std::runtime_error("too much ink for metric storage");
        val.area[i] = m->ink ? uint16_t(scaled) : missing;
        val.holes[i++] = m->ink ? m->counters : 255;
    }
    return val;
}

void render(const Reader &reader, Four &m, Mapping p, bool initial) {
    if (initial) reader.read(m[0], p, 0);
    reader.read(m[1], p, 1);
    if (!p.group || reader.compact) reader.read(m[2], p, 2);
    reader.read(m[3], p, 3);
}
} // namespace

int main(int argc, char **argv) {
    if (argc < 6) {
        std::fprintf(stderr, "usage: fit_axis FONTS PAIRS OUTPUT PIXELS WEIGHTS...\n");
        return 2;
    }
    uint16_t one = 1;
    if (*reinterpret_cast<Byte *>(&one) != 1) return 2;
    FT_Library library{};
    check(FT_Init_FreeType(&library));
    FT_Int major, minor, patch;
    FT_Library_Version(library, &major, &minor, &patch);
    FT_Done_FreeType(library);
    if (major != 2 || minor != 13 || patch != 2) {
        std::fprintf(stderr, "Expected FreeType 2.13.2, found %d.%d.%d\n", major, minor, patch);
        return 2;
    }
    const int px = std::stoi(argv[4]);
    bool compact = fs::exists(fs::path(argv[1]) / "compact.otc");
    if (px != 24 && px != 128 && !(compact && (px == 16 || px == 32))) return 2;
    std::vector<Mapping> rows;
    std::ifstream input(argv[2]);
    Mapping row{};
    while (input >> row.group >> row.duo >> row.pan) {
        if ((row.group != 0 && row.group != 1) || (!row.duo && !row.pan)) return 2;
        rows.push_back(row);
    }
    if (rows.empty() || !input.eof()) return 2;
    const fs::path outdir = argv[3];
    fs::create_directories(outdir);
    std::vector<int> weights;
    for (int i = 5; i < argc; ++i) {
        int w = std::stoi(argv[i]);
        if (w < 300 || w > 700 || std::find(weights.begin(), weights.end(), w) != weights.end()) return 2;
        weights.push_back(w);
    }
    std::vector<Four> base(rows.size());
    const double start = omp_get_wtime();
#pragma omp parallel
    {
        Reader reader(argv[1], px, compact);
        reader.weight(400);
#pragma omp for schedule(dynamic, 64)
        for (size_t j = 0; j < rows.size(); ++j)
            render(reader, base[j], rows[j], true);
#pragma omp single
        std::printf("Prepared %zu rows, %dpx, %d threads, %.2f s\n", rows.size(), px, omp_get_num_threads(),
                    omp_get_wtime() - start);
        std::vector<Record> results(rows.size());
        Four live;
#pragma omp for schedule(dynamic, 1)
        for (size_t wi = 0; wi < weights.size(); ++wi) {
            int w = weights[wi];
            reader.weight(w);
            for (size_t j = 0; j < rows.size(); ++j) {
                if (w != 400) render(reader, live, rows[j], false);
                results[j] = measure(base[j], w == 400 ? base[j] : live, !compact && rows[j].group == 1, px);
            }
            auto path = outdir / (std::to_string(w) + ".bin");
            auto tmp = path.string() + ".tmp";
            std::ofstream f;
            f.exceptions(std::ios::badbit | std::ios::failbit);
            f.open(tmp, std::ios::binary);
            f.write(reinterpret_cast<const char *>(results.data()),
                    std::streamsize(results.size() * sizeof(Record)));
            f.close();
            fs::rename(tmp, path);
            std::printf("Complete %dpx %d elapsed %.2f s\n", px, w, omp_get_wtime() - start);
            std::fflush(stdout);
        }
    }
}
