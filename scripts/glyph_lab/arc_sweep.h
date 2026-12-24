// Conservative screen for contacts between masters. Treat a line as
// a degree-elevated quadratic. On each segment of the variation model
// its three control points move linearly in normalized axis coordinates.
#pragma once
#include "compact_stream.h"
#include "pan_curve_check.h"
#include <numeric>

namespace swept {
using compact::Outline;
using pan_curves::Box;
using pan_curves::cross;
using pan_curves::P;
using std::array;
using std::max;
using std::min;
using std::vector;
inline double length2(P a) {
    return a.dot(a);
}
inline P mid(P a, P b) {
    return (a + b) * .5;
}
struct Quad {
    P a, b, c;
    double area() const { return cross(a, c) + 2 * (cross(a, b) + cross(b, c)); }
    double diam2() const { return max(length2(b - a), max(length2(c - b), length2(c - a))); }
    Quad left() const { return {a, mid(a, b), mid(mid(a, b), mid(b, c))}; }
    Quad right() const { return {mid(mid(a, b), mid(b, c)), mid(b, c), c}; }
    Box bounds() const {
        return {min({a.x, b.x, c.x}), max({a.x, b.x, c.x}), min({a.y, b.y, c.y}), max({a.y, b.y, c.y})};
    }
};
struct Segment {
    Quad p, q;
    Quad half() const { return {mid(p.a, q.a), mid(p.b, q.b), mid(p.c, q.c)}; }
    double diam2() const { return max(p.diam2(), q.diam2()); }
    double movement2(const Segment &other) const {
        double result = 0;
        for (P a : {q.a - p.a, q.b - p.b, q.c - p.c})
            for (P b : {other.q.a - other.p.a, other.q.b - other.p.b, other.q.c - other.p.c})
                result = max(result, length2(a - b));
        return result;
    }
    Box bounds() const {
        auto l = p.bounds(), r = q.bounds();
        return {min(l.x0, r.x0), max(l.x1, r.x1), min(l.y0, r.y0), max(l.y1, r.y1)};
    }
    // The two tangent vectors are collinear and point in opposite
    // directions exactly when a quadratic retraces part of its path.
    bool doubles_back() const {
        P a = p.b - p.a, b = p.c - p.b;
        P da = (q.b - q.a) - a, db = (q.c - q.b) - b;
        const double x = cross(da, db), y = cross(a, db) + cross(da, b), z = cross(a, b);
        auto bad = [&](double t) { return t >= 0 && t <= 1 && (a + da * t).dot(b + db * t) < -1.e-9; };
        if (!z && bad(0)) return true;
        if (x + y + z == 0 && bad(1)) return true;
        if (x) {
            const double det = y * y - 4 * x * z;
            if (det >= 0) {
                double u = std::sqrt(det);
                return bad((-y + u) / (2 * x)) || bad((-y - u) / (2 * x));
            }
        } else if (y) {
            return bad(-z / y);
        } else if (!z && da.dot(db) > 0) {
            return bad(-(a.dot(db) + da.dot(b)) / (2 * da.dot(db)));
        }
        return false;
    }
    bool shrinks() const {
        P a = p.c - p.a, b = q.c - q.a;
        return !cross(a, b) && a.dot(b) <= 0;
    }
};
struct Edge {
    Segment arc;
    Box box;
    int id, next;
};

// Every difference of two points at the same weight is a convex
// combination of the 3x3 differences at each endpoint of the weight
// interval. Find a vector with positive dot product against all of
// them, excluding the shared endpoints of consecutive edges. An empty
// feasible range means we must subdivide, not that there is a contact.
struct Influence {
    // 1 minus the coefficient of the shared join, at each control
    // point. Subdivision blends this exactly like the coordinates.
    double a = 1, b = 1, c = 1;
    Influence left() const { return {a, .5 * (a + b), .25 * (a + 2 * b + c)}; }
    Influence right() const { return {.25 * (a + 2 * b + c), .5 * (b + c), c}; }
};
struct HalfPlane {
    double low = -1.e100, high = 1.e100;
    P axis{};
    bool ready = false;
    double margin = 0;
    bool add(P v, bool endpoint, double scale = 1) {
        const double radius = margin * scale;
        if (!v.x && !v.y) return !endpoint;
        if (!radius) return constrain(v);
        return constrain({v.x + radius, v.y + radius}) && constrain({v.x + radius, v.y - radius}) &&
               constrain({v.x - radius, v.y + radius}) && constrain({v.x - radius, v.y - radius});
    }
    bool constrain(P v) {
        if (!v.x && !v.y) return false;
        if (!ready) {
            axis = v;
            ready = true;
            return true;
        }
        double a = axis.dot(v), b = cross(axis, v);
        if (!b) return a > 0;
        double u = -a / b;
        if (b > 0)
            low = max(low, u);
        else
            high = min(high, u);
        return high > low;
    }
    bool pairs(const Quad &p, const Quad &q, int join, Influence u, Influence v) {
        // Perturbations of the common control cancel. For weights x,y
        // on the other controls, the residual bound in each dimension
        // is eps*(x+y+abs(x-y)) = 2*eps*max(x,y).
        return add(p.a - q.a, true, max(u.a, v.a)) && add(p.a - q.c, !(join & 2), max(u.a, v.c)) &&
               add(p.c - q.a, !(join & 1), max(u.c, v.a)) && add(p.c - q.c, true, max(u.c, v.c)) &&
               add(p.a - q.b, false, max(u.a, v.b)) && add(p.c - q.b, false, max(u.c, v.b)) &&
               add(p.b - q.a, false, max(u.b, v.a)) && add(p.b - q.b, false, max(u.b, v.b)) &&
               add(p.b - q.c, false, max(u.b, v.c));
    }
};
// Include a safety margin for rasterizer rounding. A separating
// direction must work at all four corners of a box around each
// nonzero control-point difference. Permanent shared joins are exempt.
// This is a conservative filter, supplemented by tests on decoded data.
inline bool tangents(const Segment &a, double margin, int depth = 0) {
    HalfPlane cone;
    cone.margin = margin;
    if (cone.add(a.p.b - a.p.a, false) && cone.add(a.p.c - a.p.b, false) && cone.add(a.q.b - a.q.a, false) &&
        cone.add(a.q.c - a.q.b, false) && cone.ready)
        return true;
    if (depth >= 16) return false;
    auto m = a.half();
    return tangents({a.p, m}, margin, depth + 1) && tangents({m, a.q}, margin, depth + 1);
}
struct Probe {
    double margin = 0;
    int steps = 0;
    double at = 0;
    bool clear(const Segment &a, const Segment &b, int join, int depth = 0, double t = 0, double s = 1,
               Influence u = {}, Influence v = {}) {
        if (!depth && margin) {
            if (join & 1)
                u.c = v.a = 0;
            else if (join & 2)
                u.a = v.c = 0;
        }
        if (!join) {
            auto x = a.bounds(), y = b.bounds();
            if (x.x1 + margin < y.x0 || y.x1 + margin < x.x0 || x.y1 + margin < y.y0 || y.y1 + margin < x.y0)
                return true;
        }
        HalfPlane cone;
        cone.margin = margin;
        if (cone.pairs(a.p, b.p, join, u, v) && cone.pairs(a.q, b.q, join, u, v) && cone.ready) return true;
        if (depth >= 54 || ++steps > 4096) {
            at = t + s * .5;
            return false;
        }
        double x = a.diam2(), y = b.diam2(), z = a.movement2(b);
        // At a shared join, subdividing both curves shrinks their
        // relative motion at the same rate. Split the weight axis when
        // each endpoint has a separating direction but a common one
        // cannot be found.
        HalfPlane l, r;
        l.margin = r.margin = margin;
        bool by_axis = join && l.pairs(a.p, b.p, join, u, v) && r.pairs(a.q, b.q, join, u, v);
        if (by_axis || z > max(x, y)) {
            auto p = a.half(), q = b.half();
            return clear({a.p, p}, {b.p, q}, join, depth + 1, t, s * .5, u, v) &&
                   clear({p, a.q}, {q, b.q}, join, depth + 1, t + s * .5, s * .5, u, v);
        }
        if (x >= y) {
            return clear({a.p.left(), a.q.left()}, b, join & 2, depth + 1, t, s, u.left(), v) &&
                   clear({a.p.right(), a.q.right()}, b, join & 1, depth + 1, t, s, u.right(), v);
        }
        return clear(a, {b.p.left(), b.q.left()}, join & 1, depth + 1, t, s, u, v.left()) &&
               clear(a, {b.p.right(), b.q.right()}, join & 2, depth + 1, t, s, u, v.right());
    }
};
struct Finding {
    int type = 0, a = 0, b = 0, first = 0, last = 0;
    double t = 0;
};
struct Study {
    bool whole = true;
    double margin = 0;
    vector<Edge> edges;
    vector<int> order;
    Finding segment(const Outline &path, int u, int v) {
        edges.clear();
        auto pos = [&](int index, int master) {
            auto a = path[index].data[0];
            if (master) {
                a.x += path[index].data[master].x;
                a.y += path[index].data[master].y;
            }
            return P{double(a.x), double(a.y)};
        };
        auto on = [&](int j) { return (path[j].flags & 1) != 0; };
        double a0 = 0, am = 0, a1 = 0;
        for (int i = 0, first = 0; i < int(path.size()); i++) {
            if (!(path[i].flags & 128)) continue;
            int start = int(edges.size());
            for (int j = first; j <= i; j++) {
                int k = j == i ? first : j + 1, prev = j == first ? i : j - 1;
                if (on(j) && !on(k)) continue;
                auto read = [&](int m) {
                    P b = pos(j, m), c = pos(k, m);
                    if (on(j)) return Quad{b, mid(b, c), c};
                    P a = pos(prev, m);
                    return Quad{on(prev) ? a : mid(a, b), b, on(k) ? c : mid(b, c)};
                };
                Segment s{read(u), read(v)};
                if (s.diam2() == 0) continue;
                if (s.shrinks()) return {1, j, j, u, v};
                if (s.doubles_back() || (margin && !tangents(s, margin))) return {2, j, j, u, v};
                a0 += s.p.area();
                am += s.half().area();
                a1 += s.q.area();
                edges.push_back({s, s.bounds(), j, int(edges.size()) + 1});
            }
            if (int(edges.size()) - start < 2) return {3, first, i, u, v};
            edges.back().next = start;
            first = i + 1;
        }
        order.resize(edges.size());
        std::iota(order.begin(), order.end(), 0);
        std::sort(order.begin(), order.end(),
                  [&](int a, int b) { return edges[a].box.x0 < edges[b].box.x0; });
        for (size_t i = 0; i < order.size(); i++) {
            auto &a = edges[order[i]];
            for (size_t j = i + 1; j < order.size(); j++) {
                auto &b = edges[order[j]];
                if (b.box.x0 > a.box.x1 + margin) break;
                if (a.box.y0 > b.box.y1 + margin || a.box.y1 + margin < b.box.y0) continue;
                int join = (a.next == order[j] ? 1 : 0) | (b.next == order[i] ? 2 : 0);
                Probe p;
                p.margin = margin;
                if (!p.clear(a.arc, b.arc, join)) return {4, a.id, b.id, u, v, p.at};
            }
        }
        // Signed area has degree two in the interpolation factor.
        // Its derivative is linear, so its endpoint values suffice.
        a0 = std::abs(a0);
        a1 = std::abs(a1);
        am = std::abs(am);
        if (whole && (4 * am - 3 * a0 - a1 < 0 || 3 * a1 + a0 - 4 * am < 0)) return {5, 0, 0, u, v};
        return {};
    }
    Finding run(const Outline &p, bool mid) {
        auto r = segment(p, 1, 0);
        if (r.type) return r;
        if (!mid) return segment(p, 0, 3);
        r = segment(p, 0, 2);
        if (r.type) return r;
        return segment(p, 2, 3);
    }
};
} // namespace swept
