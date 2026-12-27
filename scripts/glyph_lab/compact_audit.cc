// Audit actual variable font contours on the integer weight axis. Use
// high-resolution coordinates to avoid grid-fitting or integer FUnit
// rounding when checking narrow gaps.
#include "compact_health.h"
#include "compact_geometry.h"
#include FT_OUTLINE_H
#include <iostream>
#include <omp.h>
using namespace compact;
namespace {
struct Measure {
    qcheck::State base;
    double last = 0, worst = 0;
    int count = 0, advance = 0, changes = 0, reverse = 0, cross = 0, first = 0, stat = 0;
    array<double, 5> areas{};
    vector<std::pair<int, uint32_t>> contacts;
};
void inspect(FT_Face f, int gid, qcheck::Inspect &tester, qcheck::State &dest, bool geometry) {
    ftcheck(FT_Load_Glyph(f, gid, FT_LOAD_NO_HINTING | FT_LOAD_NO_BITMAP));
    const auto &o = f->glyph->outline;
    ftcheck(FT_Outline_Check(const_cast<FT_Outline *>(&o)));
    int c = 0;
    tester.read(
        dest, o.n_points, [&](int i) { return pan_curves::P{o.points[i].x / 64., o.points[i].y / 64.}; },
        [&](int i) {
            const int tag = FT_CURVE_TAG(o.tags[i]);
            check(tag < 2, "not quadratic");
            return tag == 1;
        },
        [&](int i) {
            if (c < o.n_contours && o.contours[c] == i) {
                ++c;
                return true;
            }
            return false;
        },
        geometry);
    check(c == o.n_contours, "bad endpoints");
}
void set(FT_Face f, int w) {
    FT_Fixed value = w * 65536;
    ftcheck(FT_Set_Var_Design_Coordinates(f, 1, &value));
    ftcheck(FT_Set_Pixel_Sizes(f, 0, 16384));
}

// A contact can fit entirely between two integer weights. For a short list of
// edited glyphs visit every normalized 16.16 position, after the avar mapping.
// At this spacing rasterizer rounding can outweigh the area increment, so
// retain the integer sweep for area monotonicity.
void audit_blends(const char *file, int index, const vector<int> &gids) {
    struct Result {
        int samples = 0, first = 0, contacts = 0, winding = 0;
    };
    vector<Result> results(gids.size());
#pragma omp parallel
    {
        Library lib;
        Face font(lib.lib, file, index);
        auto face = font.face;
        qcheck::State base, active;
        qcheck::Inspect tester;
#pragma omp for schedule(dynamic)
        for (int i = 0; i < int(gids.size()); ++i) {
            auto &s = results[i];
            set(face, 400);
            inspect(face, gids[i], tester, base, true);
            for (FT_Fixed x = -65536; x <= 65536; ++x) {
                ftcheck(FT_Set_Var_Blend_Coordinates(face, 1, &x));
                ftcheck(FT_Set_Pixel_Sizes(face, 0, 16384));
                inspect(face, gids[i], tester, active, true);
                ++s.samples;
                if (active.signs != base.signs) ++s.winding;
                if (active.has_new(base)) {
                    if (!s.contacts) s.first = int(x);
                    ++s.contacts;
                }
            }
        }
    }
    std::cout << "gid\tsamples\tfirst\tnew_hits\twinding\n";
    for (int i = 0; i < int(gids.size()); ++i) {
        const auto &s = results[i];
        std::cout << gids[i] << '\t' << s.samples << '\t' << s.first << '\t' << s.contacts << '\t'
                  << s.winding << '\n';
    }
}
} // namespace
int main(int argc, char **argv) {
    if (argc >= 5 && string(argv[3]) == "--blend") {
        vector<int> gids;
        for (int i = 4; i < argc; ++i) gids.push_back(std::stoi(argv[i]));
        audit_blends(argv[1], std::stoi(argv[2]), gids);
        return 0;
    }
    if (argc != 6 && argc != 7) {
        std::cerr << "usage: compact_audit FONT FACE STEP GEOMETRY_STEP OUT.tsv [GID_MASK]\n"
                     "       compact_audit FONT FACE --blend GID [GID ...]\n";
        return 2;
    }
    int index = std::stoi(argv[2]), step = std::stoi(argv[3]), every = std::stoi(argv[4]);
    check(step > 0 && 100 % step == 0 && every >= step && every % step == 0 && 100 % every == 0,
          "bad interval");
    Library init;
    Face test(init.lib, argv[1], index);
    int n = test.face->num_glyphs;
    std::vector<Measure> status(n);
    vector<uint8_t> chosen(n, 1);
    if (argc == 7) {
        std::ifstream f(argv[6], std::ios::binary);
        f.read(reinterpret_cast<char *>(chosen.data()), n);
        check(f.good() && f.peek() == EOF, "bad audit mask");
    }
    double start = omp_get_wtime();
#pragma omp parallel
    {
        Library lib;
        Face font(lib.lib, argv[1], index);
        auto face = font.face;
        qcheck::State active;
        qcheck::Inspect tester;
        set(face, 400);
#pragma omp for schedule(static)
        for (int gid = 0; gid < n; gid++) {
            if (!chosen[gid]) continue;
            auto &s = status[gid];
            inspect(face, gid, tester, s.base, true);
            s.count = face->glyph->outline.n_points;
            s.advance = int(face->glyph->advance.x);
        }
        for (int w = 300; w <= 700; w += step) {
            set(face, w);
            const bool health = w % every == 0;
#pragma omp for schedule(static)
            for (int gid = 0; gid < n; gid++) {
                if (!chosen[gid]) continue;
                auto &s = status[gid];
                inspect(face, gid, tester, active, health);
                if (s.advance != face->glyph->advance.x || s.count != face->glyph->outline.n_points) s.stat++;
                if (active.signs != s.base.signs) s.changes++;
                if (active.area < s.last) {
                    s.reverse++;
                    s.worst = std::max(s.worst, 1. - active.area / s.last);
                }
                if (health && active.has_new(s.base)) {
                    s.cross++;
                    for (auto pair : active.hits)
                        if (!std::binary_search(s.base.hits.begin(), s.base.hits.end(), pair))
                            s.contacts.emplace_back(w, pair);
                    if (!s.first) s.first = w;
                }
                if (!(w % 100)) s.areas[(w - 300) / 100] = active.area;
                s.last = active.area;
            }
#pragma omp single
            if (w % 100 == 0) std::cout << w << " " << omp_get_wtime() - start << " s" << std::endl;
        }
    }
    std::ofstream contacts;
    contacts.exceptions(std::ios::badbit | std::ios::failbit);
    contacts.open(std::string(argv[5]) + ".pairs");
    int a = 0, b = 0, c = 0, d = 0, e = 0;
    std::ofstream out;
    out.exceptions(std::ios::failbit | std::ios::badbit);
    out.open(argv[5]);
    out << "gid\tpoints\tloops\toriginal_hits\tnew_"
           "hits\tfirst\twinding\tmetrics\treverse\tdrop\ta300\ta400\ta500\ta600\ta700\n";
    out.precision(12);
    for (int i = 0; i < n; i++) {
        if (!chosen[i]) continue;
        auto &s = status[i];
        for (const auto &pair : s.contacts)
            contacts << i << ' ' << pair.first << ' ' << pair.second << '\n';
        out << i << '\t' << s.count << '\t' << s.base.signs.size() << '\t' << s.base.hits.size() << '\t'
            << s.cross << '\t' << s.first << '\t' << s.changes << '\t' << s.stat << '\t' << s.reverse << '\t'
            << s.worst;
        for (double v : s.areas)
            out << '\t' << v;
        out << '\n';
        a += !s.base.hits.empty();
        b += s.cross > 0;
        c += s.changes > 0;
        d += s.stat > 0;
        e += s.reverse > 0;
    }
    std::cout << std::count(chosen.begin(), chosen.end(), uint8_t(1)) << " glyphs, base " << a << " new " << b
              << " winding " << c << " metrics " << d << " reversals " << e << std::endl;
}
