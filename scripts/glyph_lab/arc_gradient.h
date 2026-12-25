// Analytic derivative of gray coverage under an infinitesimal point
// movement. Split each quadratic at pixel boundaries. Its tangent
// multiplied by a control's basis function is at most cubic: two-point
// Gauss-Legendre integration on each piece is exact. Add derivatives
// from all edges touching the pixel before solving for a displacement.
#pragma once
#include "arc_fit.h"
#include "arc_rank.h"
namespace arcs {
using fit::Mask;
struct PixelGradient {
    struct Cell {
        int x, y, first;
    };
    struct Atom {
        int k, next;
        P d;
    };
    struct Coupling {
        int k;
        double xx, xy, yx, yy;
    };
    vector<vector<Coupling>> links;
    vector<Atom> atoms;
    vector<Cell> active;
    vector<int> pixels;
    vector<double> split;
    void clear(int n) {
        links.resize(n);
        for (auto &list : links)
            list.clear();
    }
    static int ink(const Mask &m, int x, int y) {
        x -= m.x;
        y -= m.y;
        return x >= 0 && y >= 0 && x < m.w && y < m.h ? m.pixels[y * m.w + x] : 0;
    }
    void intersections(double p, double u, double q) {
        int first = std::floor(std::min({p, u, q})) + 1;
        int last = std::ceil(std::max({p, u, q})) - 1;
        double a = (p - u) + (q - u), b = u - p;
        auto maybe = [&](double t) {
            if (t > 0 && t < 1) split.push_back(t);
        };
        for (int i = first; i <= last; i++) {
            double c = p - i;
            if (!a) {
                if (b) maybe(-.5 * c / b);
                continue;
            }
            double det = b * b - a * c;
            if (det <= 0) continue;
            double value = -(b + std::copysign(std::sqrt(det), b));
            maybe(value / a);
            maybe(c / value);
        }
    }
    void add(Cell &item, int k, P g) {
        for (int i = item.first; i != -1; i = atoms[i].next)
            if (atoms[i].k == k) {
                atoms[i].d += g;
                return;
            }
        atoms.push_back({k, item.first, g});
        item.first = atoms.size() - 1;
    }
    void addPair(int i, int j, P a, P b) {
        auto &row = links[i];
        auto grow = [&](Coupling &s) {
            s.xx += a.x * b.x;
            s.xy += a.x * b.y;
            s.yx += a.y * b.x;
            s.yy += a.y * b.y;
        };
        for (auto &q : row)
            if (q.k == j) {
                grow(q);
                return;
            }
        row.push_back({j, 0, 0, 0, 0});
        grow(row.back());
    }
    void accumulate(const Outline &p, const vector<P> &pos, const vector<int> &prev, const vector<int> &next,
                    const Mask &ref, const Mask &m, int px, double sign, double scale, double gain,
                    int profile, vector<Row> &rows, double share = 1.) {
        atoms.clear();
        active.clear();
        int W = m.w + 4, H = m.h + 4;
        pixels.assign(W * H, -1);
        for (int i = 0; i < int(p.size()); i++) {
            int r = prev[i], l = next[i];
            bool line = p[i].flags & 1;
            if (line && !(p[l].flags & 1)) continue;
            P v = pos[i], u = pos[r], w = pos[l];
            bool start = p[r].flags & 1, end = p[l].flags & 1;
            if (!start) u = (u + v) * .5;
            if (!end) w = (w + v) * .5;
            if (line) {
                u = v;
                v = (u + w) * .5;
            }
            split.clear();
            split.push_back(0);
            split.push_back(1);
            intersections(u.x, v.x, w.x);
            intersections(u.y, v.y, w.y);
            std::sort(split.begin(), split.end());
            for (int j = 1; j < int(split.size()); j++) {
                double left = split[j - 1], right = split[j], width = right - left;
                if (width < 1.e-10) continue;
                double mid = (left + right) * .5, s = 1. - mid;
                auto point = u * (s * s) + v * (2 * s * mid) + w * (mid * mid);
                int x = int(std::floor(point.x)), y = top_of_em(px) - 1 - int(std::floor(point.y));
                int col = x - m.x + 2, row = y - m.y + 2;
                check(col >= 0 && col < W && row >= 0 && row < H, "gradient point beyond raster");
                int &ix = pixels[row * W + col];
                if (ix < 0) {
                    ix = active.size();
                    active.push_back({x, y, -1});
                }
                auto &cell = active[ix];
                if (line) {
                    auto d = (w - u).normal() * (-sign * width);
                    add(cell, i, d * s);
                    add(cell, l, d * mid);
                } else {
                    P a{}, b{}, c{};
                    for (double side : {-.28867513459481287, .28867513459481287}) {
                        double t = mid + side * width, s = 1. - t;
                        double za = s * s * (start ? 1. : .5), zc = t * t * (end ? 1. : .5);
                        auto d = ((v - u) * s + (w - v) * t).normal() * (-sign * width);
                        a += d * za;
                        b += d * (1 - za - zc);
                        c += d * zc;
                    }
                    add(cell, r, a);
                    add(cell, i, b);
                    add(cell, l, c);
                }
            }
        }
        for (auto cell : active) {
            int current = ink(m, cell.x, cell.y), old = ink(ref, cell.x, cell.y);
            double diff = std::clamp((old - current) / 255., -.35, .35) / scale;
            double coefficient = gain * 128. / px;
            if (profile & 1024) coefficient *= 1. / std::sqrt(.25 + diff * diff);
            if (profile & 4096) {
                double length = 0;
                for (int i = cell.first; i != -1; i = atoms[i].next)
                    length += atoms[i].d.len();
                coefficient /= std::max(length, .2);
            }
            coefficient *= share * share;
            diff /= share;
            for (int i = cell.first; i != -1; i = atoms[i].next) {
                auto &a = atoms[i];
                P d = a.d * coefficient;
                auto &row = rows[a.k];
                row.rhs += d * diff;
                row.self.add({d.x * a.d.x, d.x * a.d.y, d.y * a.d.y});
                for (int j = cell.first; j != -1; j = atoms[j].next) {
                    if (i == j) continue;
                    addPair(a.k, atoms[j].k, d, atoms[j].d);
                }
            }
        }
    }
    P apply(int i, const vector<P> &shift) const {
        P sum{};
        for (auto &t : links[i]) {
            P p = shift[t.k];
            sum += P{t.xx * p.x + t.xy * p.y, t.yx * p.x + t.yy * p.y};
        }
        return sum;
    }
};
} // namespace arcs
