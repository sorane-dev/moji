// Work in the same em and point indexing as compact_audit. The release checker remains independent.
#include "compact_health.h"
#include <algorithm>
#include <cmath>
#include <cstdint>
#include <numeric>
#include <vector>
using pan_curves::P;
using std::vector;
struct Helpers {
    qcheck::Inspect qa;
    qcheck::State base, current;
    int n, m;
    const double *xy;
    const unsigned char *flags;
    const int *ends;
    vector<int> before, after, contour;
    Helpers(const double *coords, const unsigned char *f, const int *e, int count, int ncontours)
        : n(count), m(ncontours), xy(coords), flags(f), ends(e), before(n), after(n), contour(n) {
        int start = 0;
        for (int k = 0; k < m; k++) {
            for (int i = start; i <= ends[k]; i++) {
                before[i] = i == start ? ends[k] : i - 1;
                after[i] = i == ends[k] ? start : i + 1;
                contour[i] = k;
            }
            start = ends[k] + 1;
        }
        read(base, nullptr, 0);
    }
    void read(qcheck::State &out, const double *d, double t) {
        int k = 0;
        qa.read(
            out, n,
            [&](int i) {
                return P{8 * (xy[i * 2] + (d ? t * d[i * 2] : 0)),
                         8 * (xy[i * 2 + 1] + (d ? t * d[i * 2 + 1] : 0))};
            },
            [&](int i) { return (flags[i] & 1) != 0; },
            [&](int i) {
                if (k < m && i == ends[k]) {
                    ++k;
                    return true;
                }
                return false;
            });
    }
    // Only join controls incident on a new contact, preserving the movement of
    // other strokes. Every retry starts from the original predicted vectors.
    struct DSU {
        vector<int> parent, rank;
        DSU(int n) : parent(n), rank(n, 0) { std::iota(parent.begin(), parent.end(), 0); }
        int index(int j) { return parent[j] == j ? j : (parent[j] = index(parent[j])); }
        bool link(int i, int j) {
            i = index(i);
            j = index(j);
            if (i == j)
                return false;
            if (rank[j] > rank[i])
                std::swap(i, j);
            parent[j] = i;
            if (rank[i] == rank[j])
                rank[i]++;
            return true;
        }
    };
    bool include(DSU &groups, int i, int anchor) {
        bool changed = groups.link(i, anchor);
        changed |= groups.link(i, after[i]);
        if (!(flags[i] & 1))
            changed |= groups.link(i, before[i]);
        return changed;
    }
    bool check(const double *d, int side, int steps, DSU *groups = nullptr) {
        bool bad = false;
        for (int step = steps; step > 0; step--) {
            const double t = double(step) / steps;
            read(current, d, t);
            if (step == steps && (!side ? current.area >= base.area : current.area <= base.area))
                return false;
            if (!current.has_new(base) && current.signs == base.signs)
                continue;
            if (!groups)
                return false;
            bad = true;
            for (auto h : current.hits) {
                if (std::binary_search(base.hits.begin(), base.hits.end(), h))
                    continue;
                int i = h >> 16, j = h & 65535;
                include(*groups, i, i);
                include(*groups, j, i);
            }
            if (current.signs != base.signs) {
                for (int j = 0; j < n; j++)
                    if (base.signs[contour[j]] != current.signs[contour[j]])
                        groups->link(j, after[j]);
            }
        }
        return !bad;
    }
    int adjust(double *d, int side, int samples) {
        DSU groups(n);
        vector<double> orig(d, d + 2 * n);
        for (int iter = 0; iter < 12; iter++) {
            if (check(d, side, samples, &groups))
                return iter;
            vector<P> sum(n, P{0, 0});
            vector<int> count(n, 0);
            for (int i = 0; i < n; i++) {
                const int r = groups.index(i);
                sum[r] = sum[r] + P{orig[i * 2], orig[i * 2 + 1]};
                count[r]++;
            }
            bool changed = false;
            for (int i = 0; i < n; i++) {
                const int r = groups.index(i);
                if (count[r] == 1)
                    continue;
                auto v = sum[r] * (1. / count[r]);
                const double s = std::round(v.x), t = std::round(v.y);
                changed |= (s != d[2 * i] || t != d[2 * i + 1]);
                d[2 * i] = s;
                d[2 * i + 1] = t;
            }
            if (!changed)
                break;
        }
        // A chain of parallel edges can link an entire stroke (or even the
        // whole glyph). A rigid translation would then lose the weight change.
        // Recover some relative motion while leaving unrelated points alone.
        vector<double> shared(d, d + 2 * n);
        if (orig != shared) {
            for (double fraction : {.5, .25, .125}) {
                for (int i = 0; i < 2 * n; ++i)
                    d[i] = std::round(shared[i] + fraction * (orig[i] - shared[i]));
                if (check(d, side, samples))
                    return 13;
            }
        }
        std::copy(orig.begin(), orig.end(), d);
        return -1;
    }
};
extern "C" int protect(const double *xy, const unsigned char *f, const int *e, int n, int m,
                       double *delta, int side, int steps, int edit) {
    Helpers h(xy, f, e, n, m);
    return edit ? h.adjust(delta, side, steps) : h.check(delta, side, steps) ? 0 : -1;
}
extern "C" int hits(const double *p, const unsigned char *f, const int *e, int n, int m) {
    thread_local qcheck::Inspect qa;
    qcheck::State view;
    int j = 0;
    qa.read(
        view, n, [p](int i) { return pan_curves::P{8 * p[i * 2], 8 * p[i * 2 + 1]}; },
        [f](int i) { return (f[i] & 1) != 0; },
        [&](int i) {
            if (j < m && i == e[j]) {
                ++j;
                return true;
            }
            return false;
        });
    if (j != m)
        return -1;
    if (std::find(view.signs.begin(), view.signs.end(), 0) != view.signs.end())
        return -1;
    return int(view.hits.size());
}
