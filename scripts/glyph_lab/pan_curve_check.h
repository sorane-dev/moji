// Bézier-area and intersection diagnostics shared by the CFF and TT verifiers.
#pragma once
#include <algorithm>
#include <utility>
namespace pan_curves {
using std::max;
using std::min;
struct P {
    double x, y;
    P operator+(P v) const { return {x + v.x, y + v.y}; }
    P operator-(P v) const { return {x - v.x, y - v.y}; }
    P operator*(double t) const { return {x * t, y * t}; }
    bool operator==(P v) const { return x == v.x && y == v.y; }
    bool operator!=(P v) const { return !(*this == v); }
    double dot(P v) const { return x * v.x + y * v.y; }
};
inline double cross(P a, P b) {
    return a.x * b.y - a.y * b.x;
}
inline double turn(P a, P b, P c) {
    return cross(b - a, c - a);
}
struct Box {
    double x0, x1, y0, y1;
    bool misses(const Box &b) const { return x1 < b.x0 || b.x1 < x0 || y1 < b.y0 || b.y1 < y0; }
};
struct Cubic {
    P a, b, c, d;
    bool line;
    Box box() const {
        return {min(min(a.x, d.x), min(b.x, c.x)), max(max(a.x, d.x), max(b.x, c.x)),
                min(min(a.y, d.y), min(b.y, c.y)), max(max(a.y, d.y), max(b.y, c.y))};
    }
    bool flat() const {
        if (line) return true;
        P t = d - a;
        double norm = t.dot(t);
        if (norm == 0) return false;
        double u = cross(t, b - a), v = cross(t, c - a);
        // 1/64 of one font unit at 16,384 units per em.
        return max(u * u, v * v) <= norm / 4096 && t.dot(b - a) >= 0 && t.dot(d - c) >= 0;
    }
    std::pair<Cubic, Cubic> split() const {
        P ab = (a + b) * .5, bc = (b + c) * .5, cd = (c + d) * .5;
        P first = (ab + bc) * .5, second = (bc + cd) * .5, mid = (first + second) * .5;
        return {{a, ab, first, mid, false}, {mid, second, cd, d, false}};
    }
    double area() const {
        if (line) return 10 * cross(a, d);
        return 6 * (cross(a, b) + cross(c, d)) + 3 * (cross(a, c) + cross(b, c) + cross(b, d)) + cross(a, d);
    }
};

inline bool conflict(const Cubic &p, const Cubic &q, bool consecutive, int depth = 0) {
    if (p.box().misses(q.box())) return false;
    if (consecutive && p.d == q.a) {
        // Adjacent curves in disjoint half spaces meet only at the join.
        const P t = p.d - p.a, u = q.d - q.a;
        if ((t.x > 0 && u.x > 0 && p.b.x <= p.d.x && p.c.x <= p.d.x && q.b.x >= p.d.x && q.c.x >= p.d.x) ||
            (t.x < 0 && u.x < 0 && p.b.x >= p.d.x && p.c.x >= p.d.x && q.b.x <= p.d.x && q.c.x <= p.d.x) ||
            (t.y > 0 && u.y > 0 && p.b.y <= p.d.y && p.c.y <= p.d.y && q.b.y >= p.d.y && q.c.y >= p.d.y) ||
            (t.y < 0 && u.y < 0 && p.b.y >= p.d.y && p.c.y >= p.d.y && q.b.y <= p.d.y && q.c.y <= p.d.y))
            return false;
    }
    bool fp = p.flat(), fq = q.flat();
    if ((fp && fq) || depth > 32) {
        if (consecutive && p.d == q.a) return turn(p.a, p.d, q.d) == 0 && (p.d - p.a).dot(q.d - q.a) < 0;
        // Two-arc rings have another permitted join at the start.
        if (consecutive && p.a == q.d) return turn(q.a, q.d, p.d) == 0 && (p.d - p.a).dot(q.d - q.a) < 0;
        if (max(p.a.x, p.d.x) < min(q.a.x, q.d.x) || max(q.a.x, q.d.x) < min(p.a.x, p.d.x) ||
            max(p.a.y, p.d.y) < min(q.a.y, q.d.y) || max(q.a.y, q.d.y) < min(p.a.y, p.d.y))
            return false;
        return turn(p.a, p.d, q.a) * turn(p.a, p.d, q.d) <= 0 &&
               turn(q.a, q.d, p.a) * turn(q.a, q.d, p.d) <= 0;
    }
    P e = p.d - p.a, f = q.d - q.a;
    if (!fp && (fq || e.dot(e) > f.dot(f))) {
        auto [a, b] = p.split();
        return conflict(a, q, consecutive, depth + 1) || conflict(b, q, consecutive, depth + 1);
    }
    auto [a, b] = q.split();
    return conflict(p, a, consecutive, depth + 1) || conflict(p, b, consecutive, depth + 1);
}
inline bool loop(const Cubic &p, int depth = 0) {
    if (p.line || depth >= 16) return false;
    // A monotone coordinate rules out a loop.
    if ((p.a.x < p.d.x && p.a.x <= p.b.x && p.b.x <= p.c.x && p.c.x <= p.d.x) ||
        (p.a.x > p.d.x && p.a.x >= p.b.x && p.b.x >= p.c.x && p.c.x >= p.d.x) ||
        (p.a.y < p.d.y && p.a.y <= p.b.y && p.b.y <= p.c.y && p.c.y <= p.d.y) ||
        (p.a.y > p.d.y && p.a.y >= p.b.y && p.b.y >= p.c.y && p.c.y >= p.d.y))
        return false;
    auto [a, b] = p.split();
    return conflict(a, b, true) || loop(a, depth + 1) || loop(b, depth + 1);
}

} // namespace pan_curves
