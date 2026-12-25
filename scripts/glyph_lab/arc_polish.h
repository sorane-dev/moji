// Gradient of grayscale coverage with respect to the quadratic control
// points, evaluated along each outline. Work on the integer design grid.
// The final mask and geometry checks are independent of this step.
#pragma once
#include "compact_codec.h"
#include "arc_fit.h"
#include "arc_rank.h"
#include "arc_gradient.h"
#include "arc_clearance.h"

namespace arcs {
using namespace compact;
struct Polish {
    PixelGradient gradient;
    Rank &rank;
    int units;
    double scale;
    vector<Row> rows;
    vector<P> pos, motion;
    vector<int> prev, next;
    int profile, glyph = 0;
    Mask low, high, trialLow, trialHigh;
    std::array<Mask, 2> intermediate;
    explicit Polish(Rank &r, int options)
        : rank(r), units(r.units), scale(double(r.size) / units), profile(options) {}
    static int ink(const Mask &m, int x, int y) {
        int i = x - m.x, j = y - m.y;
        return i >= 0 && j >= 0 && i < m.w && j < m.h ? m.pixels[j * m.w + i] : 0;
    }
    static V value(const Vertex &p, int master) {
        V v = p.data[0];
        if (master) {
            v.x += p.data[master].x;
            v.y += p.data[master].y;
        }
        return v;
    }
    static void move(Vertex &v, int master, int x, int y) {
        v.data[master].x += x;
        v.data[master].y += y;
        if (!master)
            for (int k = 1; k < 4; k++) {
                v.data[k].x -= x;
                v.data[k].y -= y;
            }
    }
    void prepare(const Outline &p) {
        prev.resize(p.size());
        next.resize(p.size());
        int start = 0;
        for (int j = 0; j < int(p.size()); j++) {
            if (!(p[j].flags & 128)) continue;
            for (int i = start; i <= j; i++) {
                prev[i] = i == start ? j : i - 1;
                next[i] = i == j ? start : i + 1;
            }
            start = j + 1;
        }
    }
    double setup(const Outline &p, const Outline &initial, int master, int pixels, bool reset) {
        scale = double(pixels) / units;
        int n = p.size();
        rows.resize(n);
        pos.resize(n);
        motion.resize(n);
        if (reset && (profile & 2048)) gradient.clear(n);
        double signedArea = 0;
        for (int j = 0; j < n; j++) {
            auto &r = rows[j];
            if (reset || !(profile & 256)) r.count = 0;
            V a = value(p[j], master), b = value(initial[j], master);
            pos[j] = {scale * a.x, scale * a.y + std::round(64 * (top_of_em(pixels) - .88 * pixels)) / 64.};
            if (!reset) continue;
            double stiffness = (p[j].flags & 1 ? .10 : .024) * ((profile & 4) ? .35 : 1.);
            r.self = {stiffness, 0, stiffness};
            r.rhs = P{double(b.x - a.x), double(b.y - a.y)} * stiffness;
            motion[j] = {};
        }
        for (int i = 0; i < n; i++) {
            auto signed_cross = [](P a, P b) { return a.x * b.y - a.y * b.x; };
            int j = next[i], k = prev[i];
            P a = pos[k], b = pos[i], c = pos[j];
            if (p[i].flags & 1) {
                if (p[j].flags & 1) signedArea += signed_cross(b, c);
                continue;
            }
            if (!(p[k].flags & 1)) a = (a + b) * .5;
            if (!(p[j].flags & 1)) c = (c + b) * .5;
            signedArea += (2 * (signed_cross(a, b) + signed_cross(b, c)) + signed_cross(a, c)) / 3;
        }
        return signedArea > 0 ? 1. : -1.;
    }
    void measure(const Outline &p, const Mask &ref, const Mask &m, int pixels, double winding, double mix) {
        if (profile & 2048) {
            gradient.accumulate(p, pos, prev, next, ref, m, pixels, winding, scale, mix, profile, rows);
            return;
        }
        for (int i = 0; i < int(p.size()); i++) {
            int a = prev[i], c = next[i];
            bool line = p[i].flags & 1;
            if (line && !(p[c].flags & 1)) continue;
            int ids[3] = {a, i, c};
            P v = pos[i], u = pos[a], w = pos[c];
            bool start = p[a].flags & 1, end = p[c].flags & 1;
            if (!start) u = (u + v) * .5;
            if (!end) w = (w + v) * .5;
            double length = line ? (w - v).len() : (v - u).len() + (w - v).len();
            int count = std::max(2, int(std::ceil(length * 2.6)));
            for (int j = 0; j < count; j++) {
                double t = (j + .5) / count, s = 1 - t;
                P point, tangent;
                double weights[3];
                if (line) {
                    point = v * s + w * t;
                    tangent = w - v;
                    weights[0] = 0;
                    weights[1] = s;
                    weights[2] = t;
                } else {
                    point = u * (s * s) + v * (2 * s * t) + w * (t * t);
                    tangent = ((v - u) * s + (w - v) * t) * 2;
                    weights[0] = s * s * (start ? 1. : .5);
                    weights[2] = t * t * (end ? 1. : .5);
                    weights[1] = 1 - weights[0] - weights[2];
                }
                double len = tangent.len();
                if (len < 1.e-7) continue;
                P normal = tangent.normal() * (-winding / len);
                const int x = int(std::floor(point.x)), y = top_of_em(pixels) - 1 - int(std::floor(point.y));
                int old = ink(ref, x, y), now = ink(m, x, y);
                int delta = old - now;
                const bool horiz = std::abs(normal.x) >= std::abs(normal.y);
                const double fx = point.x - x, fy = point.y - std::floor(point.y);
                double here = horiz ? fx : fy;
                if (here < .2 || here > .8 || (profile & 1)) {
                    int offset = here < .5 ? -1 : 1;
                    int u = x + (horiz ? offset : 0), v = y - (horiz ? 0 : offset);
                    int z = ink(ref, u, v) - ink(m, u, v);
                    if ((!delta || delta * z >= 0) && std::abs(z) < 160) delta += z;
                }
                double d = std::clamp(delta / 255., -.35, .35) *
                           std::max(std::abs(normal.x), std::abs(normal.y)) / scale;
                double weight = len / count * (mix * 128 / pixels);
                if (profile & 1024) weight *= .62 / std::sqrt(.16 + d * d);
                if ((profile & 2) && (old >= 128) != (now >= 128)) weight *= 3;
                Matrix mat{normal.x * normal.x * weight, normal.x * normal.y * weight,
                           normal.y * normal.y * weight};
                for (int l = line ? 1 : 0; l < 3; l++) {
                    auto &r = rows[ids[l]];
                    r.rhs += normal * (weights[l] * weight * d);
                    for (int b = line ? 1 : 0; b < 3; b++) {
                        auto entry = mat * (weights[l] * weights[b]);
                        if (l == b)
                            r.self.add(entry);
                        else
                            r.add(ids[b], entry);
                    }
                }
            }
        }
    }
    void solve(Outline &p, const Outline &initial, int master) {
        int n = int(p.size());
        for (int it = 0; it < 8; it++)
            for (int j = 0; j < n; j++) {
                const auto &r = rows[j];
                P rhs = r.rhs;
                for (int l = 0; l < r.count; l++) {
                    const auto &item = r.links[l];
                    rhs = rhs - item.weight * motion[item.j];
                }
                if (profile & 2048) rhs = rhs - gradient.apply(j, motion);
                P trial = r.self.invert(rhs);
                V origin = value(initial[j], master), now = value(p[j], master);
                P prior{double(now.x - origin.x), double(now.y - origin.y)};
                double radius = (p[j].flags & 1) ? 3.4 : 7.;
                if (profile & 512) radius *= 1.8;
                if (profile & 32768) radius *= 1.5;
                if (profile & 131072) radius *= 1.4;
                P diff = prior + trial;
                if (diff.norm2() > radius * radius) trial = diff.unit() * radius - prior;
                if (it >= 3) {
                    P center = trial.rounded(), best{};
                    double loss = 1.e30;
                    for (int a = -1; a <= 1; a++)
                        for (int b = -1; b <= 1; b++) {
                            P u = center + P{double(a), double(b)};
                            if ((u + prior).norm2() > radius * radius + .1) continue;
                            double cost = u.dot(r.self * u - rhs * 2);
                            if (!master && (profile & 192)) {
                                double bonus = (profile & 128) ? ((profile & 64) ? 3. : 1.) : .33;
                                for (int i : {prev[j], next[j]}) {
                                    V p0 = value(p[i], master);
                                    P delta = P{double(now.x - p0.x), double(now.y - p0.y)} + u - motion[i];
                                    auto price = [](double x) {
                                        return (std::abs(x) >= .5) + (std::abs(x) >= 255.5);
                                    };
                                    cost += bonus * (price(delta.x) + price(delta.y));
                                }
                            }
                            if (cost < loss) {
                                loss = cost;
                                best = u;
                            }
                        }
                    trial = best;
                }
                motion[j] = trial;
            }
        for (int j = 0; j < n; j++)
            move(p[j], master, int(motion[j].x), int(motion[j].y));
    }
    int adjust(Outline &p, const Outline &initial, int master, int rounds, bool keep) {
        int sample = (master == 0 ? 1 : master == 1 ? 0 : master == 2 ? 2 : 4);
        const int hi = (profile & 32) ? 224 : 256, lo = 64;
        double h = (profile & 8) ? ((profile & 32) ? .64 : .5) : 0, l = (profile & 16) ? .18 : 0;
        const double b = 1. - h - l;
        // A linear positive segment lets us also optimize the two named
        // instances that share the endpoint being moved.
        const double joint = (profile & 8192) && !keep && (master == 0 || master == 3)
                                 ? ((profile & 65536)   ? .8
                                    : (profile & 16384) ? .45
                                                        : .20)
                                 : 0;
        if (h) rank.target(glyph, sample, hi, high);
        if (l) rank.target(glyph, sample, lo, low);
        auto score = [&](const Outline &shape) {
            double value = b * rank.score(shape, sample, keep);
            auto extra = [&](int px, const Mask &target, Mask &drawn) {
                rank.draw.render(rank.lib.lib, shape, units, px, Rank::ws[sample], rank.knee, keep, drawn);
                return drawn.ink && target.ink ? int(overlap(drawn, target)) : 0;
            };
            if (h) value += h * extra(hi, high, trialHigh);
            if (l) value += l * extra(lo, low, trialLow);
            if (joint)
                for (int k = 2; k <= 3; k++) {
                    auto &m = intermediate[k - 2];
                    rank.draw.render(rank.lib.lib, shape, units, Rank::size, Rank::ws[k], rank.knee, false,
                                     m);
                    if (m.ink && rank.reference[k].ink) value += joint * overlap(m, rank.reference[k]);
                }
            // Only the default master changes the glyf stream. Measure
            // the byte price of real flags and coordinates, including
            // padding, when deciding whether to accept the whole step.
            if (!master && (profile & 524288)) {
                compact_codec::Glyph encoded;
                compact_codec::encode_glyph(shape, encoded);
                value -= .86 * encoded.glyf.size();
            }
            return value;
        };
        double current = score(p);
        for (int turn = 0; turn < rounds; turn++) {
            double sign = setup(p, initial, master, Rank::size, true);
            measure(p, rank.reference[sample], rank.current, Rank::size, sign, b);
            if (h) {
                setup(p, initial, master, hi, false);
                measure(p, high, trialHigh, hi, sign, h);
            }
            if (l) {
                setup(p, initial, master, lo, false);
                measure(p, low, trialLow, lo, sign, l);
            }
            if (joint)
                for (int k = 2; k <= 3; k++) {
                    double t = k == 2 ? rank.knee : (rank.knee + 1.) * .5;
                    constexpr int px = Rank::size;
                    const double factor = double(px) / units;
                    for (size_t i = 0; i < p.size(); i++) {
                        V a = p[i].data[0], d = p[i].data[3];
                        pos[i] = {factor * (a.x + t * d.x),
                                  factor * (a.y + t * d.y) +
                                      std::round(64 * (top_of_em(px) - .88 * px)) / 64.};
                    }
                    gradient.accumulate(p, pos, prev, next, rank.reference[k], intermediate[k - 2], px, sign,
                                        factor, joint, profile, rows, master ? t : 1. - t);
                }
            Outline trial = p;
            solve(trial, initial, master);
            double after = score(trial);
            if (after <= current) break;
            p.swap(trial);
            current = after;
        }
        return current;
    }
};
} // namespace arcs
