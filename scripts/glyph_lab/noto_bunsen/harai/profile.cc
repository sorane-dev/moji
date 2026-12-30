// Measure two flanks of a possible left sweep on the *finished* regular face.
// Sampling is only for finding the taper. Edits split the original quadratics.
#include "pan_curve_check.h"
#include <cmath>
#include <vector>

namespace {
using pan_curves::P;
using std::max;
using std::min;
using std::vector;

double length(P a) { return std::hypot(a.x, a.y); }

struct Loop {
    vector<P> pts;
    vector<double> arc;
    void append(P a) {
        double d = pts.empty() ? 0 : length(pts.back() - a);
        if (!pts.empty() && d < 1e-6) return;
        pts.push_back(a);
        arc.push_back(arc.empty() ? 0 : arc.back() + d);
    }

    // A run of consecutive TrueType controls has implicit midpoints.
    Loop(int first, int last, const double *xy, const unsigned char *flags) {
        auto next = [&](int i) { return i > last ? first : i; };
        auto at = [&](int i) { return P{xy[next(i)*2], xy[next(i)*2+1]}; };
        auto on = [&](int i) { return flags[next(i)] & 1; };
        int i = first;
        if (on(first)) append(at(i++));
        else if (on(last)) append(at(last));
        else append((at(last) + at(first)) * .5);
        for (; i <= last; ++i) {
            if (on(i)) {
                append(at(i));
                continue;
            }
            P a = pts.back(), b = at(i);
            P c = on(i + 1) ? at(i + 1) : (b + at(i + 1)) * .5;
            // Chord error at most 0.15/1000 em, regardless of handle length.
            int n = max(1, int(std::ceil(std::sqrt(length(a + c - b*2) / .60))));
            for (int j = 1; j <= n; ++j) {
                double t = double(j) / n;
                append(a*((1-t)*(1-t)) + b*(2*t*(1-t)) + c*(t*t));
            }
        }
        append(pts.front());
    }

    vector<P> samples(int n, int pad) const {
        vector<P> p(n + 2*pad);
        double dt = arc.back() / n;
        for (int i = 0, j = 1; i < n; ++i) {
            double target = i * dt;
            while (arc[j] < target) ++j;
            double t = (target - arc[j-1]) / (arc[j] - arc[j-1]);
            p[i+pad] = pts[j-1] * (1-t) + pts[j] * t;
        }
        for (int i = 0; i < pad; ++i) {
            p[i] = p[pad + (i + 2*n - pad) % n];
            p[i + pad + n] = p[pad + i % n];
        }
        return p;
    }
};

// Profile transverse slices, advancing from the end until a flank turns
// back on itself. Stop there rather than counting an intersecting stroke.
constexpr int PAD = 96;
int flank(const P *p, int tip, int step, int n, double unit, P dir, P normal,
          const double *depths, int k, double *out) {
    int count = 0;
    double peak = 0;
    for (int j = tip + step; std::abs(j) < min(PAD, n/2); j += step) {
        P a = p[j-step] - p[tip], b = p[j] - p[tip];
        double x = a.dot(dir), y = b.dot(dir);
        if (y < peak - .08*unit) break;
        peak = max(peak, y);
        while (count < k && y >= unit*depths[count]) {
            double t = (unit*depths[count] - x) / (y-x);
            out[count++] = (a + (b-a)*t).dot(normal) / unit;
        }
        if (count == k) break;
    }
    return count;
}
}

// Input in 1000/em with y down. Output rows contain ring, tip, tangent,
// axial error, valid length, then widths and offsets in local stroke units.
extern "C" int profiles(const double *xy, const unsigned char *flags, const int *ends,
                        int rings, double unit, const double *depths, int k,
                        double *results, int limit) {
    int count = 0, first = 0;
    vector<double> left(k), right(k);
    for (int ring = 0; ring < rings; ++ring) {
        Loop loop(first, ends[ring], xy, flags);
        first = ends[ring]+1;
        if (loop.arc.back() < unit*3.1 || loop.pts.size() < 4) continue;
        // 24 samples per stroke width. Look just over one width back
        // for two nearly parallel arms, with the tip between them.
        int n = int(std::round(loop.arc.back() / unit * 24));
        auto pts = loop.samples(n, PAD);
        for (int i = 0; i < n; ++i) {
            const P *p = &pts[i+PAD];
            auto mid = [&](int j) { return (p[j] + p[-j]) * .5; };
            P dir = (mid(31) - mid(9)) * .55 + (mid(24) - mid(8)) * .45;
            double len = length(dir);
            if (len < .41*unit || dir.x <= .035*unit || dir.y > -.02*unit) continue;
            dir = dir * (1/len);
            P normal{dir.y, -dir.x}, diff = p[27] - p[-27];
            double w = diff.dot(normal)/unit, error = std::abs(diff.dot(dir))/unit;
            if (w < .35 || w > 1.65 || error > .10) continue;
            if ((p[27]-p[13]).dot(dir) < .30*unit || (p[-27]-p[-13]).dot(dir) < .30*unit)
                continue;
            int tip = 0;
            for (int j = -16; j <= 16; ++j)
                if ((p[j] - p[tip]).dot(dir) < 0) tip = j;
            int a = flank(p, tip, -1, n, unit, dir, normal, depths, k, left.data());
            int b = flank(p, tip, 1, n, unit, dir, normal, depths, k, right.data());
            int m = min(a,b);
            if (m < 10 || right[5]-left[5] < .28) continue;
            if (count >= limit) return -1;
            double *r = results + count++ * (7 + 2*k);
            r[0] = ring;
            r[1] = p[tip].x;
            r[2] = p[tip].y;
            r[3] = dir.x;
            r[4] = dir.y;
            r[5] = error;
            r[6] = m;
            for (int j = 0; j < m; ++j) {
                r[7+j] = right[j] - left[j];
                r[7+k+j] = (right[j] + left[j]) * .5;
            }
        }
    }
    return count;
}
