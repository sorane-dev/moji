// Transfer learned motion to the original quadratic point basis. The
// neutral point stream is locked; no contour changes or re-tracing.
#include "compact_geometry.h"
#include <chrono>
#include <iostream>
#include <numeric>
#include <omp.h>
using namespace compact;

namespace {
struct Line {
    Masters left, right;
    P min, max, dir;
    double inv;
    Line(const Masters &a, const Masters &b) : left(a), right(b) {
        const auto &x = a[0], &y = b[0];
        min = {std::min(x.x, y.x), std::min(x.y, y.y)};
        max = {std::max(x.x, y.x), std::max(x.y, y.y)};
        dir = y - x;
        inv = 1. / dir.norm2();
    }
};

struct Box {
    P min{1e10, 1e10}, max{-1e10, -1e10};
    int left = 0, right = 0, begin = 0, end = 0;
    double distance2(P p) const {
        double dx = std::max({min.x - p.x, p.x - max.x, 0.});
        double dy = std::max({min.y - p.y, p.y - max.y, 0.});
        return dx * dx + dy * dy;
    }
};

struct Match {
    double distance = 1e30, t = 0;
    int edge = -1;
};
struct Surface {
    vector<Line> lines;
    vector<Box> boxes;
    void flatten(const Masters &a, const Masters &b, const Masters &c, const Masters &d, int depth = 0) {
        double dev = 0;
        for (int i = 0; i < 4; i++) {
            dev = std::max({dev, (b[i] * 2 - a[i] - c[i]).norm2(), (c[i] * 2 - b[i] - d[i]).norm2()});
        }
        if (dev < 0.20 || depth >= 12) {
            if ((d[0] - a[0]).norm2() > 1e-12) lines.emplace_back(a, d);
            return;
        }
        auto e = mix(a, b, .5), f = mix(b, c, .5), g = mix(c, d, .5);
        auto h = mix(e, f, .5), i = mix(f, g, .5), j = mix(h, i, .5);
        flatten(a, e, h, j, depth + 1);
        flatten(j, i, g, d, depth + 1);
    }
    explicit Surface(const Shape &s) {
        lines.reserve(s.pts.size() * 3);
        cubics(s, [&](bool, bool line, const auto &a, const auto &b, const auto &c, const auto &d, bool) {
            if (!line)
                flatten(a, b, c, d);
            else if ((d[0] - a[0]).norm2() > 1e-12)
                lines.emplace_back(a, d);
        });
        check(!lines.empty(), "no surface");
        boxes.reserve(lines.size());
        split(0, int(lines.size()));
    }
    int split(int a, int b) {
        int n = int(boxes.size());
        Box box;
        boxes.emplace_back();
        for (int i = a; i < b; i++) {
            const auto &e = lines[i];
            box.min.x = std::min(box.min.x, e.min.x);
            box.min.y = std::min(box.min.y, e.min.y);
            box.max.x = std::max(box.max.x, e.max.x);
            box.max.y = std::max(box.max.y, e.max.y);
        }
        if (b - a <= 10) {
            box.begin = a;
            box.end = b;
        } else {
            int mid = (a + b) / 2;
            bool x = box.max.x - box.min.x > box.max.y - box.min.y;
            std::nth_element(
                lines.begin() + a, lines.begin() + mid, lines.begin() + b, [x](const Line &l, const Line &r) {
                    return x ? l.min.x + l.max.x < r.min.x + r.max.x : l.min.y + l.max.y < r.min.y + r.max.y;
                });
            box.left = split(a, mid);
            box.right = split(mid, b);
        }
        boxes[n] = box;
        return n;
    }
    void query(int n, P p, P normal, Match &hit) const {
        const Box &b = boxes[n];
        if (!b.end) {
            int i = b.left, j = b.right;
            double u = boxes[i].distance2(p), v = boxes[j].distance2(p);
            if (u > v) {
                std::swap(i, j);
                std::swap(u, v);
            }
            if (u <= hit.distance) query(i, p, normal, hit);
            if (v <= hit.distance) query(j, p, normal, hit);
            return;
        }
        for (int i = b.begin; i < b.end; i++) {
            const Line &e = lines[i];
            const P rel = p - e.left[0];
            double t = std::clamp(rel.dot(e.dir) * e.inv, 0., 1.);
            double dist = (rel - e.dir * t).norm2();
            if (dist > hit.distance) continue;
            // Prefer parallel edges near narrow gaps without assuming which
            // winding convention the teacher used.
            const double d = e.dir.dot(normal);
            dist += 2. * d * d * e.inv;
            if (dist < hit.distance) hit = {dist, t, i};
        }
    }
    Masters offsets(P p, P normal, double &worst) const {
        Match hit;
        query(0, p, normal, hit);
        const Line &edge = lines[hit.edge];
        Masters q = mix(edge.left, edge.right, hit.t);
        worst = std::max(worst, (q[0] - p).norm2());
        for (int k = 1; k < 4; k++)
            q[k] = q[k] - q[0];
        q[0] = {};
        return q;
    }
};

struct Basis {
    int index[3]{};
    double scale[3]{};
    int n = 0;
    void add(int i, double w) {
        if (w == 0) return;
        for (int j = 0; j < n; ++j)
            if (index[j] == i) {
                scale[j] += w;
                return;
            }
        check(n < 3, "quadratic basis size");
        index[n] = i;
        scale[n] = w;
        n++;
    }
    P point(const Shape &shape, int m = 0) const {
        P p;
        for (int j = 0; j < n; ++j)
            p += shape.pts[index[j]].m[m] * scale[j];
        return p;
    }
};
struct Sample {
    Basis basis;
    P normal;
    double weight;
};

// Visit every TrueType segment, including implicit on-curves half way
// between consecutive controls, even across the start of the contour.
template <class Callback> void visit(const Shape &s, Callback fn) {
    int start = 0;
    for (int end : s.ends) {
        for (int i = start; i <= end; ++i) {
            auto prev = i == start ? end : i - 1;
            auto next = i == end ? start : i + 1;
            const auto &p = s.pts;
            bool line = p[i].tag == 1;
            if (line && p[next].tag != 1) continue;
            P b = p[i].m[0], a = line ? b : p[prev].m[0], c = p[next].m[0];
            const bool left = !line && !p[prev].tag, right = !line && !p[next].tag;
            if (left) a = (a + b) * .5;
            if (right) c = (b + c) * .5;
            double length = (b - a).len() + (c - b).len();
            const int count = std::clamp(int(std::ceil(length / 21.)), line ? 2 : 5, 48);
            for (int k = 0; k <= count; ++k) {
                double t = double(k) / count, u = 1. - t;
                double wa = line ? 0 : u * u, wb = line ? u : 2 * t * u, wc = line ? t : t * t;
                if (left) {
                    wa *= .5;
                    wb += wa;
                }
                if (right) {
                    wc *= .5;
                    wb += wc;
                }
                Basis basis;
                basis.add(prev, wa);
                basis.add(i, wb);
                basis.add(next, wc);
                const P tangent = line ? c - a : (b - a) * u + (c - b) * t;
                // Corners influence both edges and should remain stable.
                double weight = (k == 0 || k == count) ? 1.8 : 1.;
                fn(Sample{basis, tangent.normal().unit(), weight});
            }
        }
        start = end + 1;
    }
}

// Each sample involves at most three adjacent variables. Solve the
// resulting cyclic banded normal equations with diagonal preconditioning.
struct Metric {
    double xx = 0, yy = 0, xy = 0;
    P operator*(P p) const { return {xx * p.x + xy * p.y, xy * p.x + yy * p.y}; }
    Metric operator*(double s) const { return {xx * s, yy * s, xy * s}; }
    Metric &operator+=(Metric m) {
        xx += m.xx;
        yy += m.yy;
        xy += m.xy;
        return *this;
    }
    Metric inverse() const {
        double d = xx * yy - xy * xy;
        return {yy / d, xx / d, -xy / d};
    }
};

struct Equation {
    array<int, 5> index{};
    array<Metric, 5> value{};
    int n = 0;
    Masters rhs{};
    void add(int i, Metric w) {
        for (int j = 0; j < n; j++)
            if (index[j] == i) {
                value[j] += w;
                return;
            }
        check(n < 5, "too many neighbours");
        index[n] = i;
        value[n++] = w;
    }
};
struct Fit {
    vector<Equation> system;
    explicit Fit(int n) : system(n) {
        for (int i = 0; i < n; i++)
            system[i].add(i, {1e-7, 1e-7, 0});
    }
    void update(const Basis &basis, double weight, const Masters &offset, P n, double tangent) {
        // Minimize the signed error perpendicular to a stroke. Weakly
        // constrain tangential motion to regularize isolated smooth spans.
        double w = 1. - tangent;
        Metric metric{tangent + w * n.x * n.x, tangent + w * n.y * n.y, w * n.x * n.y};
        for (int j = 0; j < basis.n; j++) {
            Equation &eq = system[basis.index[j]];
            Metric v = metric * (basis.scale[j] * weight);
            for (int k = 0; k < basis.n; k++)
                eq.add(basis.index[k], v * basis.scale[k]);
            for (int k = 1; k <= 3; k++)
                eq.rhs[k] += v * offset[k];
        }
    }
    void solve(Shape &out) const {
        const int n = int(system.size());
        vector<P> x(n), r(n), p(n), z(n);
        vector<Metric> inv(n);
        for (int i = 0; i < n; ++i)
            inv[i] = system[i].value[0].inverse();
        for (int k = 1; k <= 3; k++) {
            double sq = 0;
            for (int i = 0; i < n; i++) {
                r[i] = system[i].rhs[k];
                p[i] = inv[i] * r[i];
                x[i] = {};
                sq += p[i].dot(r[i]);
            }
            for (int step = 0; step < 30 && sq > n * 1e-6; step++) {
                double scale = 0;
                for (int i = 0; i < n; i++) {
                    auto &eq = system[i];
                    P v;
                    for (int j = 0; j < eq.n; j++)
                        v += eq.value[j] * p[eq.index[j]];
                    z[i] = v;
                    scale += p[i].dot(v);
                }
                double a = sq / scale, next = 0;
                for (int i = 0; i < n; i++) {
                    x[i] += p[i] * a;
                    r[i] = r[i] - z[i] * a;
                    next += r[i].dot(inv[i] * r[i]);
                }
                double beta = next / sq;
                for (int i = 0; i < n; i++)
                    p[i] = inv[i] * r[i] + p[i] * beta;
                sq = next;
            }
            for (int i = 0; i < n; i++)
                out.pts[i].m[k] = out.pts[i].m[0] + x[i];
        }
    }
};

Shape reference(const FT_Outline &o) {
    Shape out;
    for (int i = 0; i < o.n_contours; i++)
        out.ends.push_back(o.contours[i]);
    for (int i = 0; i < o.n_points; i++) {
        P p{double(o.points[i].x), double(o.points[i].y)};
        out.add({p, p, p, p}, FT_CURVE_TAG(o.tags[i]));
    }
    return out;
}

double transfer(Shape &base, const Shape &vf, double tangent) {
    Surface source(vf);
    Fit fit(base.pts.size());
    double worst = 0;
    visit(base, [&](const Sample &pt) {
        auto shifts = source.offsets(pt.basis.point(base), pt.normal, worst);
        fit.update(pt.basis, pt.weight, shifts, pt.normal, tangent);
    });
    fit.solve(base);
    return std::sqrt(worst);
}
} // namespace

int main(int argc, char **argv) {
    if (argc < 5 || argc > 8) {
        std::cerr << "usage: compact_native REF_TTF VARIABLE_OTC INDEX OUT.bgv [UNITS [STRIDE [TANGENT]]]\n";
        return 2;
    }
    const int face = std::stoi(argv[3]), units = argc >= 6 ? std::stoi(argv[5]) : 2048;
    const int stride = argc >= 7 ? std::stoi(argv[6]) : 1;
    const double tangent = argc >= 8 ? std::stod(argv[7]) : 0.12;
    check(tangent > 0 && tangent <= 1, "invalid tangent penalty");
    check((face == 0 || face == 1) && stride >= 1 && units % 2048 == 0 && units <= 16384, "bad arguments");
    Library init;
    Face source(init.lib, argv[1], 0);
    const int n = source.face->num_glyphs;
    Teacher teacher(init.lib, argv[2], face);
    check(int(teacher.offsets.size()) == n + 1, "different glyph counts");
    check(source.face->units_per_EM == 2048, "reference units");
    vector<std::string> output(n);
    vector<double> error(n);
    const auto start = omp_get_wtime();
    size_t points = 0;
    int errors = 0;
#pragma omp parallel reduction(+ : points)
    {
        Library library;
        Face ref(library.lib, argv[1], 0);

#pragma omp for schedule(dynamic, 32)
        for (int i = 0; i < n; i++)
            try {
                Shape base = reference(ref.outline(i));
                // acgjm's space has one degenerate point and no ink.
                if (i && !(face == 1 && i == 1) && !base.pts.empty() && (i % stride == 0)) {
                    error[i] = transfer(base, teacher.get(i, 2048), tangent);
                }
                output[i] = encode(base, units / 2048.);
                points += base.pts.size();
            } catch (const std::exception &error) {
#pragma omp critical
                {
                    if (++errors <= 20) std::cerr << i << " failed " << error.what() << '\n';
                }
            }
    }
    if (errors) {
        std::cerr << errors << " failures\n";
        return 1;
    }
    save(argv[4], units, output);
    std::ofstream report(std::string(argv[4]) + ".tsv");
    report << "gid\tmax_distance_2048\n";
    for (int i = 0; i < n; i++)
        report << i << '\t' << error[i] << '\n';
    std::cout << n << " glyphs " << points << " points " << omp_get_wtime() - start << " s\n";
}
