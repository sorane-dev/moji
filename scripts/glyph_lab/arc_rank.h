#pragma once
#include "compact_geometry.h"
#include <memory>
#include "fit_measures.h"
#include "fit_raster.h"
#include FT_OUTLINE_H
#include <iostream>
#include <numeric>
#include <omp.h>
namespace arcs {
using namespace compact;
using namespace fit;
struct Draw {
    vector<FT_Vector> points;
    vector<unsigned char> tags;
    vector<unsigned short> ends;
    void render(FT_Library lib, const Outline &p, int units, int px, int weight, double knee, bool full,
                Mask &m) {
        points.clear();
        tags.clear();
        ends.clear();
        const double scale = px * 64. / units;
        double light = std::max(0., (400. - weight) / 100.);
        double mid = full ? std::max(0., std::min((weight - 400.) / 100., (700. - weight) / 200.)) : 0;
        double bold = full ? (weight >= 500 ? (weight - 500.) / 200. : 0)
                           : (weight >= 500 ? knee + (1. - knee) * (weight - 500.) / 200.
                                            : knee * std::max(0., (weight - 400.) / 100.));
        for (auto &v : p) {
            auto &a = v.data;
            auto coord = [&](int x, int l, int b, int h) {
                double u = x + light * l + mid * b + bold * h;
                return std::lround(scale * u);
            };
            long x = coord(a[0].x, a[1].x, a[2].x, a[3].x);
            long y = coord(a[0].y, a[1].y, a[2].y, a[3].y) + std::lround(64. * (top_of_em(px) - .88 * px));
            points.push_back({x, y});
            tags.push_back(v.flags & 1);
            if (v.flags & 128) ends.push_back(points.size() - 1);
        }
        bitmap(lib, m, px);
    }
    void bitmap(FT_Library lib, Mask &m, int px) {
        FT_Outline outline{};
        outline.n_contours = ends.size();
        outline.n_points = points.size();
        outline.points = points.data();
        outline.tags = reinterpret_cast<decltype(outline.tags)>(tags.data());
        outline.contours = reinterpret_cast<decltype(outline.contours)>(ends.data());
        FT_BBox box;
        FT_Outline_Get_CBox(&outline, &box);
        int x0 = box.xMin >> 6, y0 = box.yMin >> 6, x1 = (box.xMax + 63) >> 6, y1 = (box.yMax + 63) >> 6;
        FT_Outline_Translate(&outline, -64 * x0, -64 * y0);
        m.x = x0;
        m.y = top_of_em(px) - y1;
        m.w = x1 - x0;
        m.h = y1 - y0;
        check(m.w >= 0 && m.h >= 0 && m.w <= px * 8 && m.h <= px * 8, "raster extent");
        if (!m.w || !m.h) {
            m.ink = 0;
            return;
        }
        m.pixels.assign(m.w * m.h, 0);
        FT_Bitmap tmp{};
        tmp.rows = m.h;
        tmp.width = tmp.pitch = m.w;
        tmp.buffer = m.pixels.data();
        tmp.pixel_mode = FT_PIXEL_MODE_GRAY;
        tmp.num_grays = 256;
        ftcheck(FT_Outline_Get_Bitmap(lib, &outline, &tmp));
        m.ink = std::accumulate(m.pixels.begin(), m.pixels.end(), 0u);
    }
};

// The solver ranks candidate splines against actual FreeType masks.
// A second pass on the serialized OTC checks the precise axis mapping,
// including avar fixed-point rounding, phantom points and IUP.
struct Rank {
    Library lib;
    static constexpr int size = 128;
    static constexpr array<int, 5> ws = {300, 400, 500, 600, 700};
    array<std::unique_ptr<Face>, 5> sources;
    array<Mask, 5> reference;
    Draw draw;
    Mask current;
    int units;
    double knee;
    Rank(const char *name, int idx, int upm, int peak) : units(upm), knee(peak / 16384.) {
        for (int k = 0; k < 5; k++) {
            sources[k] = std::make_unique<Face>(lib.lib, name, idx, ws[k]);
            ftcheck(fit_size(sources[k]->face, size));
        }
    }
    void target(int gid, int k, int pixels, Mask &r) {
        auto f = sources[k]->face;
        ftcheck(fit_size(f, pixels));
        ftcheck(FT_Load_Glyph(f, gid, FT_LOAD_NO_HINTING | FT_LOAD_NO_BITMAP | FT_LOAD_RENDER));
        const auto g = f->glyph;
        auto &b = g->bitmap;
        r.x = g->bitmap_left;
        r.y = top_of_em(pixels) - g->bitmap_top;
        r.w = b.width;
        r.h = b.rows;
        r.pixels.clear();
        if (r.w && r.h) {
            check(r.w == b.pitch && b.pixel_mode == FT_PIXEL_MODE_GRAY, "gray reference");
            r.pixels.assign(b.buffer, b.buffer + r.w * r.h);
        }
        r.ink = std::accumulate(r.pixels.begin(), r.pixels.end(), 0u);
    }
    void load(int gid) {
        for (int k = 0; k < 5; k++)
            target(gid, k, size, reference[k]);
    }
    int score(const Outline &p, int k, bool keep) {
        auto &r = reference[k];
        if (p.empty()) return r.ink ? 0 : 65534;
        draw.render(lib.lib, p, units, size, ws[k], knee, keep, current);
        if (!r.ink || !current.ink) return !r.ink && !current.ink ? 65534 : 0;
        return overlap(current, r);
    }
    bool keep_medium(const Outline &p) {
        int total = 0;
        for (int k : {2, 3}) {
            int delta = score(p, k, true) - score(p, k, false);
            if (delta > 182) return true;
            total += delta;
        }
        return total > 150;
    }
};
} // namespace arcs
