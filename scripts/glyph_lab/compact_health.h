// Closed quadratic contours. All tests operate on the same 16,384-em
// grid as the CFF2 verifier, including for half-integral implicit points.
#pragma once
#include "pan_curve_check.h"
#include <cmath>
#include <cstdint>
#include <numeric>
#include <vector>

namespace qcheck {
using namespace pan_curves;
using std::vector;

struct Edge {
    Cubic curve;
    Box bounds;
    int next, id;
};
struct State {
    vector<int> signs;
    vector<uint32_t> hits;
    double area = 0;
    void clear() {
        signs.clear();
        hits.clear();
        area = 0;
    }
    bool has_new(const State &original) const {
        return !std::includes(original.hits.begin(), original.hits.end(), hits.begin(), hits.end());
    }
};

struct Inspect {
    vector<Edge> edges;
    vector<int> order;
    template <class XY, class Tag, class End>
    void read(State &out, int count, XY at, Tag on, End ends, bool test = true) {
        out.clear();
        edges.clear();
        int first = 0;
        for (int last = 0; last < count; last++) {
            if (!ends(last)) continue;
            double area = 0;
            int begin = int(edges.size());
            for (int i = first; i <= last; i++) {
                int prev = i == first ? last : i - 1, next = i == last ? first : i + 1;
                bool straight = on(i);
                if (straight && !on(next)) continue;
                P b = at(i), c = at(next);
                Cubic curve{b, b, c, c, true};
                if (!straight) {
                    P a = at(prev);
                    if (!on(prev)) a = (a + b) * .5;
                    if (!on(next)) c = (b + c) * .5;
                    curve = {a, (a + b * 2.) * (1. / 3.), (c + b * 2.) * (1. / 3.), c, false};
                }
                if (curve.a == curve.d && (straight || curve.a == b)) continue;
                if (test) edges.push_back({curve, curve.box(), int(edges.size()) + 1, i});
                // Integrate the original quadratic, before converting its handles
                // to thirds. Six times the signed area stays exact for integer
                // and half-integer TT points, even for a collapsed contour.
                P a = curve.a;
                area += straight ? 3 * cross(a, c)
                                 : cross(a, c) + 2 * (cross(a, b) + cross(b, c));
            }
            if (test && int(edges.size()) > begin) edges.back().next = begin;
            out.signs.push_back((area > 0) - (area < 0));
            out.area += area;
            first = last + 1;
        }
        out.area = std::abs(out.area) / 6;
        if (!test) return;
        int n = int(edges.size());
        order.resize(n);
        std::iota(order.begin(), order.end(), 0);
        std::sort(order.begin(), order.end(),
                  [&](int a, int b) { return edges[a].bounds.x0 < edges[b].bounds.x0; });
        auto add = [&](int a, int b) {
            out.hits.push_back((uint32_t(std::min(a, b)) << 16) | std::max(a, b));
        };
        for (int i = 0; i < n; i++) {
            const Edge &p = edges[order[i]];
            if (p.curve.a == p.curve.d) add(p.id, p.id);
            for (int j = i + 1; j < n; j++) {
                const Edge &q = edges[order[j]];
                if (q.bounds.x0 > p.bounds.x1) break;
                if (q.bounds.y0 > p.bounds.y1 || p.bounds.y0 > q.bounds.y1) continue;
                if (p.next == order[j] && q.next == order[i]) continue;
                if ((q.next == order[i]) ? conflict(q.curve, p.curve, true)
                                         : conflict(p.curve, q.curve, p.next == order[j]))
                    add(p.id, q.id);
            }
        }
        std::sort(out.hits.begin(), out.hits.end());
    }
};
} // namespace qcheck
