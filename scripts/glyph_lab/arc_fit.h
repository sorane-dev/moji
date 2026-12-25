// Jointly fit the four CFF2 masters to a single TrueType point order.
// Geometric tolerances are relative to 2048 units/em, independently of
// the encoding precision. The DP chooses line(s), or quadratic splines
// with implicit joins, between original on-curve points.
#pragma once
#include "compact_geometry.h"
#include <tuple>
#include <limits>
namespace arcs {
using namespace compact;

struct Segment {
    Masters a, b, c, d;
    bool line;
    Masters sample(double t) const {
        if (line) return mix(a, d, t);
        const double s = 1 - t;
        Masters p;
        for (int k = 0; k < 4; k++)
            p[k] = a[k] * (s * s * s) + b[k] * (3 * s * s * t) + c[k] * (3 * s * t * t) + d[k] * (t * t * t);
        return p;
    }
    bool empty() const {
        for (int k = 0; k < 4; k++)
            if ((d[k] - a[k]).norm2() > 1.e-16 ||
                (!line && ((b[k] - a[k]).norm2() > 1.e-16 || (c[k] - a[k]).norm2() > 1.e-16)))
                return false;
        return true;
    }
};
struct Node {
    Masters p;
    array<double, 4> s{};
};
struct Spline {
    int n = 0;
    std::array<Masters, 4> c;
    double cost = 0;
};
struct Options {
    double rest, motion;
    int controls;
    double weight = 0, thin = 0;
    int refine = 0;
    double grid = 0;
    int profile = 0;
    double importance(int k) const {
        if (profile & 1) return k == 0 ? .34 : k == 2 ? .16 : .25;
        return k ? .13 : .61;
    }
    double tol(int k) const { return k == 0 ? rest : motion; }
};
struct Basis {
    int seg;
    double u, v;
    Basis(double t, int n) : seg(std::clamp(int(t), 0, n - 1)), u(t - seg), v(1 - u) {}
    template <int K> void eval(const P *z, P &a, P &tangent, P &diff2) const {
        const P p = seg ? (z[seg] + z[seg + 1]) * .5 : z[0];
        const P b = z[seg + 1];
        const P q = seg + 1 == K ? z[K + 1] : (z[seg + 2] + b) * .5;
        a = p * (v * v) + b * (2 * u * v) + q * (u * u);
        tangent = (b - p) * (2 * v) + (q - b) * (2 * u);
        diff2 = (q + p - b * 2) * 2;
    }
    template <int K> P weights(P a, P b, double (&r)[K]) const {
        P intercept{};
        for (int j = 0; j < K; j++)
            r[j] = 0;
        r[seg] = 2 * u * v;
        if (seg > 0) {
            r[seg - 1] = v * v * .5;
            r[seg] += v * v * .5;
        } else
            intercept += a * (v * v);
        if (seg + 1 < K) {
            r[seg + 1] = u * u * .5;
            r[seg] += u * u * .5;
        } else
            intercept += b * (u * u);
        return intercept;
    }
};
template <int K> struct LS {
    double a[2 * K][2 * K + 1]{};
    void add(const double (&r)[K], P e, double w, P tangent = {}) {
        const double c = tangent.norm2() > 1.e-16 ? .966 / tangent.norm2() : 0;
        const double xx = w * (1 - c * tangent.x * tangent.x);
        const double yy = w * (1 - c * tangent.y * tangent.y);
        const double xy = -w * c * tangent.x * tangent.y;
        for (int i = 0; i < K; i++) {
            const int u = 2 * i;
            for (int j = 0; j <= i; j++) {
                const int v = 2 * j;
                double h = r[i] * r[j];
                a[u][v] += h * xx;
                a[u + 1][v] += h * xy;
                if (i != j) a[u][v + 1] += h * xy;
                a[u + 1][v + 1] += h * yy;
            }
            a[u][2 * K] += r[i] * (e.x * xx + e.y * xy);
            a[u + 1][2 * K] += r[i] * (e.x * xy + e.y * yy);
        }
    }
    bool solve(P *z) {
        constexpr int n = 2 * K;
        for (int i = 0; i < n; i++) {
            const double d = a[i][i];
            if (!(d > 1.e-10)) return false;
            for (int j = i + 1; j < n; j++) {
                const double q = a[j][i] / d;
                for (int k = i + 1; k <= j; k++)
                    a[j][k] -= q * a[k][i];
                a[j][n] -= q * a[i][n];
            }
        }
        double x[n];
        for (int i = n - 1; i >= 0; i--) {
            double value = a[i][n];
            for (int j = i + 1; j < n; j++)
                value -= a[j][i] * x[j];
            x[i] = value / a[i][i];
        }
        for (int j = 0; j < K; j++)
            z[j + 1] = {x[j * 2], x[j * 2 + 1]};
        return true;
    }
};

#include "arc_refine.h"
struct Fit {
    Refine adjuster;
    Options cfg;
    static constexpr int LIMIT = 20, SAMPLES = 8, MAX = LIMIT * SAMPLES + 1;
    vector<Node> path;
    vector<int> knot;
    // Chord-length weighted samples. Make corners explicit even on short segments.
    void prepare(const vector<Segment> &loop, int pivot) {
        path.clear();
        path.push_back({loop[pivot].a, {}});
        knot.clear();
        knot.push_back(0);
        for (size_t j = 0; j < loop.size(); j++) {
            const auto &e = loop[(pivot + j) % loop.size()];
            int samples = SAMPLES;
            if (e.line) {
                double longest = 0;
                for (int k = 0; k < 4; k++)
                    longest = std::max(longest, (e.d[k] - e.a[k]).norm2());
                samples = longest > 14400 ? 8 : longest > 1024 ? 4 : 2;
            }
            for (int s = 1; s <= samples; s++) {
                Node v{s == samples ? e.d : e.sample(s / double(samples)), {}};
                const auto &u = path.back();
                for (int k = 0; k < 4; k++)
                    v.s[k] = u.s[k] + (v.p[k] - u.p[k]).len();
                path.push_back(v);
            }
            knot.push_back(int(path.size()) - 1);
        }
    }
    bool line(int start, int end, double &loss) const {
        if (end - start <= 2) return true;
        for (int k : {0, 3, 1, 2}) {
            const P a = path[start].p[k], d = path[end].p[k] - a;
            const double d2 = d.norm2(), tol = cfg.tol(k), bound = tol * tol;
            double last = 0, peak = 0, area = 0;
            const double inv = d2 > 1.e-15 ? 1 / d2 : 0;
            for (int i = start + 1; i < end; i++) {
                P p = path[i].p[k] - a;
                double t = std::clamp(p.dot(d) * inv, 0., 1.);
                double err = (p - d * t).norm2();
                if (err > bound || (t < last && (last - t) * (last - t) * d2 > bound)) return false;
                last = std::max(last, t);
                peak = std::max(peak, err);
                area += std::sqrt(err) * (path[i + 1].s[k] - path[i - 1].s[k]) * .5;
            }
            loss += (peak / bound + cfg.weight * area) * cfg.importance(k);
        }
        return true;
    }
    template <int K> bool fit(int start, int end, int k, Spline &seg) const {
        const double tol = cfg.tol(k);
        double t[MAX], w[MAX];
        const Node *p = path.data() + start;
        const int n = end - start;
        const double len = p[n].s[k] - p[0].s[k];
        if (n <= K || len < 1.e-6) return false;
        P z[K + 2];
        z[0] = p[0].p[k];
        z[K + 1] = p[n].p[k];
        const double bound = tol * tol;
        LS<K> init;
        for (int i = 1; i < n; i++) {
            t[i] = (p[i].s[k] - p[0].s[k]) * K / len;
            w[i] = .65 + (p[i + 1].s[k] - p[i - 1].s[k]) / len * n * .175;
            double r[K];
            auto offset = Basis(t[i], K).weights(z[0], z[K + 1], r);
            init.add(r, p[i].p[k] - offset, w[i]);
        }
        if (!init.solve(z)) return false;
        double prev = 1.e10;
        for (int it = 0; it < 5; it++) {
            double peak = 0, last = 0, area = 0;
            for (int i = 1; i < n; i++) {
                const P target = p[i].p[k];
                P u, v, a;
                for (int pass = 0; pass < 3; pass++) {
                    Basis(t[i], K).template eval<K>(z, u, v, a);
                    const P e = u - target;
                    const double d = v.norm2(), div = std::max(d * .7, d + e.dot(a));
                    if (div < 1.e-16) break;
                    double dt = std::clamp(e.dot(v) / div, -.29, .29);
                    t[i] = std::clamp(t[i] - dt, 0., double(K));
                    if (std::abs(dt) < 1.e-5) break;
                }
                if (t[i] < last) t[i] = last;
                last = t[i];
                Basis(t[i], K).template eval<K>(z, u, v, a);
                double err = (u - target).norm2();
                peak = std::max(peak, err);
                area += std::sqrt(err) * (p[i + 1].s[k] - p[i - 1].s[k]) * .5;
                if (peak > bound * (it == 0 ? 64 : it == 1 ? 16 : 6)) return false;
            }
            if (peak <= bound && (it > 0 || peak <= .19 * bound)) {
                // Check the other direction too. A badly conditioned spline
                // may be accurate at every forward sample and still double
                // back between two widely spaced samples of a line.
                double perimeter = 0;
                for (int j = 0; j <= K; j++)
                    perimeter += (z[j + 1] - z[j]).len();
                if (perimeter > 1.8 * len + tol) return false;
                for (int j = 1; j < 6 * K; j++) {
                    P u, v, a;
                    Basis(j / 6., K).template eval<K>(z, u, v, a);
                    double dist = 1.e20;
                    for (int l = 0; l < n; l++) {
                        P edge = p[l + 1].p[k] - p[l].p[k], r = u - p[l].p[k];
                        double dx = edge.norm2();
                        double t = dx < 1.e-10 ? 0. : std::clamp(r.dot(edge) / dx, 0., 1.);
                        dist = std::min(dist, (r - edge * t).norm2());
                        if (dist <= bound * 1.7) break;
                    }
                    if (dist > bound * 1.7) return false;
                }
                for (int j = 0; j < K; j++)
                    seg.c[j][k] = z[j + 1];
                seg.cost += (peak / bound + cfg.weight * area) * cfg.importance(k);
                return true;
            }
            if (it == 4 || (it > 1 && peak > prev * .999)) return false;
            prev = peak;
            LS<K> update;
            for (int i = 1; i < n; i++) {
                P u, v, a;
                Basis here(t[i], K);
                here.template eval<K>(z, u, v, a);
                double r[K];
                here.weights(z[0], z[K + 1], r);
                P e = p[i].p[k] - u;
                update.add(r, e, w[i] * (1 + std::min(1., e.norm2() / peak)), v);
            }
            P change[K + 2];
            if (!update.solve(change)) return false;
            for (int j = 1; j <= K; j++) {
                if (change[j].norm2() > len * len) return false;
                z[j] += change[j];
            }
        }
        return false;
    }
    bool spline(int start, int end, int count, Spline &seg) const {
        seg.n = count;
        for (int k : {0, 3, 1, 2}) {
            bool good = false;
            switch (count) {
            case 1:
                good = fit<1>(start, end, k, seg);
                break;
            case 2:
                good = fit<2>(start, end, k, seg);
                break;
            case 3:
                good = fit<3>(start, end, k, seg);
                break;
            case 4:
                good = fit<4>(start, end, k, seg);
                break;
            }
            if (!good) return false;
        }
        return true;
    }
    // Cost in units of one typical encoded vertex. A path with two
    // short coordinate deltas may be cheaper than the same number of
    // unrelated control points. Long weight deltas break a byte run.
    double storage(int a, int b, const Spline &seg) const {
        double price = 0;
        const Masters *current = &path[a].p;
        for (int i = 0; i <= seg.n; i++) {
            const auto &next = i == seg.n ? path[b].p : seg.c[i];
            auto width = [](double v) { return (std::abs(v) > .5) + (std::abs(v) > 255.5); };
            P step = (next[0] - (*current)[0]) * cfg.grid;
            P move = (next[3] - next[0]) * cfg.grid;
            auto wide = [](double v) { return v > 127.5 || v < -128.5; };
            price += 5 + width(step.x) + width(step.y) + 2 * (wide(move.x) + wide(move.y));
            current = &next;
        }
        return price / 7.5;
    }
    struct State {
        double cost = 1.e30;
        int prev = -1;
        Spline seg;
    };
    vector<State> best;
    // A last resort for a sharp individual cubic. Interior samples follow
    // the same parameter for all masters. The loop later adds its end.
    void backup(Shape &target, int start, int end) {
        for (int k = start + 1; k < end; k++)
            target.add(path[k].p, 1);
    }
    bool contour(Shape &out, const vector<Segment> &loop) {
        const int n = int(loop.size());
        check(n > 0, "empty contour");
        int pivot = 0;
        double strength = -1;
        for (int i = 0; i < n; i++) {
            const auto &s = loop[i], &prev = loop[(i + n - 1) % n];
            P incoming = prev.d[0] - (prev.line ? prev.a[0] : prev.c[0]);
            P next = (s.line ? s.d[0] : s.b[0]) - s.a[0];
            double L = std::min((prev.d[0] - prev.a[0]).len(), (s.d[0] - s.a[0]).len());
            double str = (1 - incoming.unit().dot(next.unit())) * std::min(1., L / 14.);
            if (str > strength) {
                strength = str;
                pivot = i;
            }
        }
        prepare(loop, pivot);
        best.clear();
        best.resize(n + 1);
        best[0].cost = 0;
        for (int i = 0; i < n; i++) {
            int fails = 0;
            for (int j = i + 1; j <= std::min(i + LIMIT, n); j++) {
                auto &dest = best[j];
                auto &src = best[i];
                bool ok = false;
                const int a = knot[i], b = knot[j];
                for (int k = 0; k <= std::max(cfg.controls, j == i + 1 ? 3 : 0); k++) {
                    double price = src.cost + k + 1;
                    if (price > dest.cost + .001) {
                        ok = true;
                        break;
                    }
                    if (j == n && i == 0 && (k < 2 || n > 1)) continue;
                    if (j == n && src.prev == 0 && src.seg.n == 0 && k == 0) continue;
                    Spline seg;
                    bool fits = k == 0 ? line(a, b, seg.cost) : spline(a, b, k, seg);
                    if (!fits) continue;
                    if (cfg.profile & 16) price = src.cost + storage(a, b, seg);
                    if (!k && cfg.thin > 0) {
                        double d2 = 144;
                        for (int q = 0; q < 4; q++)
                            d2 = std::min(d2, (path[b].p[q] - path[a].p[q]).norm2());
                        if (d2 < 64) price += cfg.thin * (1. - std::sqrt(d2) / 8);
                    }
                    price += seg.cost * .16;
                    if (price < dest.cost) dest = {price, i, seg};
                    ok = true;
                    if (price < src.cost + k + 2) break;
                }
                if (!ok && j == i + 1 && dest.prev < 0) {
                    dest = {src.cost + 8, i, {}};
                    dest.seg.n = -1;
                }
                if (ok && j > i + 1 && best[j].prev == j - 1 && j >= i + 5) break;
                if (ok)
                    fails = 0;
                else if (++fails >= 2)
                    break;
            }
        }
        vector<int> back;
        for (int j = n; j > 0; j = best[j].prev) {
            check(best[j].prev >= 0 && best[j].prev < j, "bad chain");
            back.push_back(j);
        }
        int prev = 0, from = out.pts.size();
        vector<Anchor> anchors;
        for (auto it = back.rbegin(); it != back.rend(); it++) {
            const auto &s = best[*it].seg;
            anchors.push_back({knot[prev], int(out.pts.size()) - from});
            out.add(path[knot[prev]].p, 1);
            if (s.n < 0) backup(out, knot[prev], knot[*it]);
            for (int i = 0; i < s.n; i++)
                out.add(s.c[i], 0);
            prev = *it;
        }
        if (int(out.pts.size()) - from < 3) {
            out.pts.resize(from);
            for (size_t i = 0; i + 1 < path.size(); i++)
                out.add(path[i].p, 1);
        } else if (cfg.refine > 0) {
            anchors.push_back({knot[n], int(out.pts.size()) - from});
            for (int m = 0; m < 4; m++)
                adjuster.adjust(path, anchors, out, from, m, cfg.refine, cfg.grid, cfg.profile);
        }
        out.close();
        return true;
    }
    Shape convert(const Shape &source) {
        vector<Segment> loop;
        Shape out;
        cubics(source, [&](bool first, bool line, const Masters &a, const Masters &b, const Masters &c,
                           const Masters &d, bool last) {
            if (first) loop.clear();
            Segment seg{a, b, c, d, line};
            if (!seg.empty()) loop.push_back(seg);
            if (last) contour(out, loop);
        });
        return out;
    }
};
} // namespace arcs
