// Compare *locations* of enclosed white areas. Counting them alone can
// hide an opening and a new enclosure in the same glyph. Use only full
// pixels here. Contrast, readability and stroke semantics are separate.
#pragma once
#include "compact_geometry.h"
namespace arc_counters {
using namespace compact;
struct Run {
    int x0, x1, y, id;
};
struct Map {
    vector<Run> spans;
    vector<int> parent, areas;
    int root(int x) {
        while (x != parent[x]) {
            parent[x] = parent[parent[x]];
            x = parent[x];
        }
        return x;
    }
    // Global device coordinates, positive y down, origin at the pen.
    void segment(const uint8_t *pixels, int w, int h, int pitch, int dx, int dy, int threshold) {
        spans.clear();
        parent.clear();
        parent.push_back(0);
        int prev = 0;
        for (int y = 0; y < h && w > 0; y++) {
            const auto *p = pixels + y * pitch;
            int stop = spans.size();
            for (int x = 0; x < w;) {
                while (x < w && p[x] >= threshold)
                    x++;
                int a = x;
                while (x < w && p[x] < threshold)
                    x++;
                if (a == x) break;
                int k = (a == 0 || x == w || y == 0 || y == h - 1) ? 0 : -1;
                while (prev < stop && spans[prev].x1 <= a + dx)
                    prev++;
                for (int i = prev; i < stop && spans[i].x0 < x + dx; i++) {
                    int r = root(spans[i].id);
                    if (k < 0)
                        k = r;
                    else if (k != r) {
                        parent[std::max(r, k)] = std::min(r, k);
                        k = std::min(r, k);
                    }
                }
                if (k < 0) {
                    k = parent.size();
                    parent.push_back(k);
                }
                spans.push_back({a + dx, x + dx, y + dy, k});
            }
            prev = stop;
        }
        areas.assign(parent.size(), -1);
        int count = 0;
        for (auto &s : spans) {
            int k = root(s.id);
            if (!k)
                s.id = -1;
            else {
                if (areas[k] < 0) areas[k] = count++;
                s.id = areas[k];
            }
        }
        spans.erase(std::remove_if(spans.begin(), spans.end(), [](auto &s) { return s.id < 0; }),
                    spans.end());
        areas.assign(count, 0);
        for (const auto &s : spans)
            areas[s.id] += s.x1 - s.x0;
    }
    int load(FT_Face f, int gid, int flags, int threshold) {
        ftcheck(FT_Load_Glyph(f, gid, flags | FT_LOAD_RENDER | FT_LOAD_NO_BITMAP));
        const auto &g = f->glyph;
        const auto &b = g->bitmap;
        check(!b.width || !b.rows || (int(b.width) == b.pitch && b.pixel_mode == FT_PIXEL_MODE_GRAY),
              "gray bitmap");
        segment(b.buffer, b.width, b.rows, b.pitch, g->bitmap_left, -g->bitmap_top, threshold);
        if (!b.width || !b.rows) return 0;
        for (unsigned i = 0; i < b.width * b.rows; i++)
            if (b.buffer[i]) return 1;
        return 0;
    }
};
struct Match {
    int original, observed, matched, large, large_matched;
};
struct Compare {
    vector<int> overlap, mate, seen;
    // Distinct small-image components must match distinct originals.
    // Retain as many agreements as possible. Break ties in favour of
    // enclosures covering at least one square pixel after projection.
    bool add(int i, int attempt, const Map &a, const Map &b, int square) {
        for (int j = 0; j < int(b.areas.size()); j++) {
            if (seen[j] == attempt) continue;
            int both = overlap[i * b.areas.size() + j];
            int combined = a.areas[i] + b.areas[j] * square - both;
            if (4 * both < combined) continue;
            seen[j] = attempt;
            if (mate[j] < 0 || add(mate[j], attempt, a, b, square)) {
                mate[j] = i;
                return true;
            }
        }
        return false;
    }
    Match run(const Map &a, const Map &b, int scale) {
        int n = a.areas.size(), m = b.areas.size(), square = scale * scale;
        overlap.assign(size_t(n) * m, 0);
        // Intersect runs on the fine grid without allocating an upsampled image.
        size_t k = 0;
        for (const auto &r : a.spans) {
            while (k < b.spans.size() && (b.spans[k].y + 1) * scale <= r.y)
                k++;
            for (size_t l = k; l < b.spans.size() && b.spans[l].y * scale <= r.y; l++) {
                const auto &s = b.spans[l];
                int w = std::min(r.x1, s.x1 * scale) - std::max(r.x0, s.x0 * scale);
                if (w > 0) overlap[r.id * m + s.id] += w;
            }
        }
        mate.assign(m, -1);
        seen.assign(m, -1);
        Match result{n, m, 0, 0, 0};
        for (bool large : {true, false})
            for (int i = 0; i < n; i++)
                if ((a.areas[i] >= square) == large) {
                    bool found = add(i, i, a, b, square);
                    result.matched += found;
                    result.large += large;
                    result.large_matched += large && found;
                }
        return result;
    }
};
} // namespace arc_counters
