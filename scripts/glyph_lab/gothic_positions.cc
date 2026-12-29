// Compare the same pair at every FreeType 26.6 pixel origin.
// Keep the real origin. Centring on each glyph's bounds hides placement changes.
#include "compact_geometry.h"

#include <cstdio>
#include <type_traits>
#include <iostream>
#include <memory>
#include <sstream>
#include FT_OUTLINE_H
#include <omp.h>

using namespace compact;

namespace {
constexpr int cuts[] = {0, 96, 128, 160};
constexpr int modes[] = {FT_LOAD_NO_HINTING, FT_LOAD_FORCE_AUTOHINT,
                         FT_LOAD_FORCE_AUTOHINT | FT_LOAD_TARGET_LIGHT, FT_LOAD_NO_AUTOHINT};
struct Raster {
    array<uint8_t, 36 * 36> data{};
    FT_Library lib{};
    FT_Outline outline{};
    vector<FT_Vector> points;
    vector<std::remove_pointer_t<decltype(outline.tags)>> tags;
    vector<std::remove_pointer_t<decltype(outline.contours)>> contours;
    FT_Bitmap image{};
    int x = 0, y = 0;

    // Grid fitting precedes the fractional translation. Load the hinted
    // outline once per size, and copy the slot before the next glyph loads.
    void prepare(FT_Face face, int id, int size, int flags) {
        ftcheck(FT_Load_Glyph(face, id, flags | FT_LOAD_NO_BITMAP));
        auto slot = face->glyph;
        lib = slot->library;
        outline = slot->outline;
        check(slot->format == FT_GLYPH_FORMAT_OUTLINE && outline.n_contours > 0 &&
                  outline.n_points > 0, "expected a nonempty outline");
        points.assign(outline.points, outline.points + outline.n_points);
        tags.assign(outline.tags, outline.tags + outline.n_points);
        contours.assign(outline.contours, outline.contours + outline.n_contours);
        outline.points = points.data();
        outline.tags = tags.data();
        outline.contours = contours.data();
        int pad = size / 4, side = size + 2 * pad;
        image.rows = image.width = image.pitch = side;
        image.buffer = data.data();
        image.pixel_mode = FT_PIXEL_MODE_GRAY;
        image.num_grays = 256;
        int baseline = int(face->size->metrics.ascender / 64) + pad;
        FT_Outline_Translate(&outline, 64 * pad, 64 * (side - baseline));
        FT_BBox box;
        FT_Outline_Get_CBox(&outline, &box);
        check(box.xMin >= 32 && box.yMin >= 32 && box.xMax <= side * 64 - 32 &&
                  box.yMax <= side * 64 - 32, "padded canvas too small");
        x = y = 0;
    }

    void draw(int dx, int dy) {
        std::fill_n(data.data(), image.rows * image.pitch, 0);
        FT_Outline_Translate(&outline, dx - x, dy - y);
        x = dx;
        y = dy;
        ftcheck(FT_Outline_Get_Bitmap(lib, &outline, &image));
    }
};

// Bit zero means exact grayscale equality. The remaining bits flag
// identical masks at each binary cut. All four are tested independently.
int matches(const Raster &a, const Raster &b, int length) {
    int result = 15;
    for (int j = 0; j < length && result; ++j) {
        int x = a.data[j], y = b.data[j];
        if (x == y) continue;
        result &= ~1;
        for (int i = 1; i < 4; ++i)
            if ((x >= cuts[i]) != (y >= cuts[i])) result &= ~(1 << i);
    }
    return result;
}

struct Pair {
    int face, left, right, changed;
};
struct Hit {
    int size, dx, dy, before, after;
};

vector<Hit> scan(FT_Face old, FT_Face now, Pair pair, int mode, int step) {
    // The auto-hinter derives font-wide measures. Re-render both sides of
    // these pairs even if only one of their outlines changed.
    if (mode == 1 || mode == 2) pair.changed = 3;
    Raster a, b, next_a, next_b;
    vector<Hit> out;
    for (int size = 9; size <= 24; ++size) {
        ftcheck(FT_Set_Pixel_Sizes(old, size, size));
        ftcheck(FT_Set_Pixel_Sizes(now, size, size));
        int side = size + 2 * (size / 4);
        a.prepare(old, pair.left, size, modes[mode]);
        b.prepare(old, pair.right, size, modes[mode]);
        if (pair.changed & 1) next_a.prepare(now, pair.left, size, modes[mode]);
        if (pair.changed & 2) next_b.prepare(now, pair.right, size, modes[mode]);
        for (int dx = -32 + step; dx <= 32; dx += step) {
            for (int dy = -32 + step; dy <= 32; dy += step) {
                a.draw(dx, dy);
                b.draw(dx, dy);
                if (pair.changed & 1) next_a.draw(dx, dy);
                if (pair.changed & 2) next_b.draw(dx, dy);
                int u = matches(a, b, side * side);
                int v = matches(pair.changed & 1 ? next_a : a, pair.changed & 2 ? next_b : b,
                                side * side);
                if (u | v) out.push_back({size, dx, dy, u, v});
            }
        }
    }
    return out;
}

struct Worker {
    Library lib;
    Face old[2], now[2];
    Worker(const char *a, const char *b)
        : old{{lib.lib, a, 0}, {lib.lib, a, 1}},
          now{{lib.lib, b, 0}, {lib.lib, b, 1}} {}
};

void run(int argc, char **argv) {
    check(argc == 5, "usage: positions before.otc after.otc mode step < pairs.txt");
    int mode = std::stoi(argv[3]), step = std::stoi(argv[4]);
    check(mode >= 0 && mode < int(std::size(modes)) && step > 0 && step <= 32 && 32 % step == 0,
          "invalid mode or grid");
    Library library;
    FT_Int major, minor, patch;
    FT_Library_Version(library.lib, &major, &minor, &patch);
    std::cout << major << "." << minor << "." << patch << "\n";
    vector<Pair> pairs;
    Pair p{};
    string line;
    while (std::getline(std::cin, line)) {
        std::istringstream input(line);
        check(bool(input >> p.face >> p.left >> p.right >> p.changed) && (input >> std::ws).eof(),
              "invalid row");
        check((p.face == 0 || p.face == 1) && p.left > 0 && p.right > 0 &&
                  p.left != p.right && 1 <= p.changed && p.changed <= 3, "invalid pair");
        pairs.push_back(p);
    }
    check(std::cin.eof() && !pairs.empty(), "missing input");
    vector<vector<Hit>> output(pairs.size());
    const int threads = std::min(omp_get_max_threads(), int(pairs.size()));
    vector<string> errors(threads);
    vector<std::unique_ptr<Worker>> workers;
    for (int j = 0; j < threads; ++j)
        workers.push_back(std::make_unique<Worker>(argv[1], argv[2]));
#pragma omp parallel num_threads(threads)
    {
        // Each worker owns the faces and library. FreeType objects are not shared.
        int thread = omp_get_thread_num();
        Worker &w = *workers[thread];
#pragma omp for schedule(dynamic, 1)
        for (int j = 0; j < int(pairs.size()); ++j) {
            if (!errors[thread].empty()) continue;
            try {
                auto job = pairs[j];
                output[j] = scan(w.old[job.face].face, w.now[job.face].face,
                                 job, mode, step);
            } catch (const std::exception &e) {
                errors[thread] = e.what();
            }
        }
    }
    for (const auto &error : errors) if (!error.empty()) throw std::runtime_error(error);
    for (size_t j = 0; j < pairs.size(); ++j) {
        auto pair = pairs[j];
        for (auto h : output[j]) {
            for (int i = 0; i < 4; i++) {
                int mask = 1 << i;
                if ((h.before | h.after) & mask)
                    std::printf("%d\t%d\t%d\t%d\t%d\t%d\t%d\t%d\t%d\n", pair.face, pair.left,
                                pair.right, h.size, h.dx, h.dy, cuts[i],
                                int(bool(h.before & mask)), int(bool(h.after & mask)));
            }
        }
    }
    std::cout << "complete " << pairs.size() << "\n";
}
} // namespace

int main(int argc, char **argv) {
    try {
        run(argc, argv);
    } catch (const std::exception &e) {
        std::cerr << e.what() << "\n";
        return 1;
    }
}
