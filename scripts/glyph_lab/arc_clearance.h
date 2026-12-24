// Constrain all masters and check the actual weight segments. Work on
// integer, absolute control positions; editing the default does not
// silently translate the other masters.
#pragma once
#include "compact_stream.h"
#include "compact_health.h"
#include <map>
#include <numeric>
namespace clearance {
using namespace compact;
using Vec = pan_curves::P;
using Curve = pan_curves::Cubic;
using State = qcheck::State;

struct Weights {
    int a, b;
    double u;
    Weights(int w, double knee, bool middle) {
        if (w <= 400) {
            a = 0;
            b = 1;
            u = (400. - w) / 100;
        } else if (!middle) {
            a = 0;
            b = 3;
            u = w <= 500 ? knee * (w - 400) / 100 : knee + (1 - knee) * (w - 500) / 200;
        } else if (w < 500) {
            a = 0;
            b = 2;
            u = (w - 400) / 100.;
        } else {
            a = 2;
            b = 3;
            u = (w - 500) / 200.;
        }
    }
};
struct Control {
    array<V, 4> p;
    int previous = 0, next = 0, start = 0, stop = 0;
    bool on = true, end = false;
    Vec at(Weights f, double units) const {
        V l = p[f.a], r = p[f.b];
        return {units * (l.x + f.u * (r.x - l.x)), units * (l.y + f.u * (r.y - l.y))};
    }
};
struct Trial {
    int coord, master;
    V offset;
};
struct Fixer {
    int upm;
    double knee;
    bool middle;
    vector<Control> v, initial;
    qcheck::Inspect inspector;
    State measured, temp;
    vector<int> sign;
    int stride = 25;
    Fixer(int units, double positive) : upm(units), knee(positive) {}
    void prepare(const Outline &p, bool keep) {
        v.resize(p.size());
        middle = keep;
        int start = 0;
        for (int t = 0; t < int(p.size()); t++) {
            Control &c = v[t];
            c.p = p[t].data;
            for (int m = 1; m < 4; m++) {
                c.p[m].x += c.p[0].x;
                c.p[m].y += c.p[0].y;
            }
            c.on = p[t].flags & 1;
            c.end = p[t].flags & 128;
            if (c.end) {
                for (int j = start; j <= t; j++) {
                    v[j].previous = j == start ? t : j - 1;
                    v[j].next = j == t ? start : j + 1;
                    v[j].start = start;
                    v[j].stop = t;
                }
                start = t + 1;
            }
        }
        initial = v;
        inspect(400, measured, true);
        sign = measured.signs;
    }
    void write(Outline &p) {
        for (size_t i = 0; i < v.size(); i++) {
            auto &c = p[i];
            c.data = v[i].p;
            for (int m = 1; m < 4; m++) {
                c.data[m].x -= c.data[0].x;
                c.data[m].y -= c.data[0].y;
            }
        }
    }
    void inspect(int w, State &state, bool health) {
        Weights f(w, knee, middle);
        inspector.read(
            state, v.size(), [&](int t) { return v[t].at(f, 16384. / upm); }, [&](int t) { return v[t].on; },
            [&](int t) { return v[t].end; }, health);
    }
    int penalty(const State &s) const {
        int res = 0;
        for (int i = 0; i < int(s.signs.size()); i++)
            res += s.signs[i] == 0 || (sign[i] && s.signs[i] != sign[i]);
        return int(s.hits.size()) + res * 50;
    }
    vector<int> support(uint32_t h) const {
        vector<int> ids;
        auto add = [&](int i) {
            if (std::find(ids.begin(), ids.end(), i) == ids.end()) ids.push_back(i);
        };
        for (int a : {int(h >> 16), int(h & 65535)}) {
            add(a);
            add(v[a].next);
            if (!v[a].on) add(v[a].previous);
        }
        return ids;
    }
    // Search the two incident arcs for the smallest local grid motion
    // that removes a collision without creating a larger one elsewhere.
    bool correction(int w, int iterations, int reach) {
        Weights f(w, knee, middle);
        vector<int> masters;
        if (f.u < .98) masters.push_back(f.a);
        if (f.u > .02) masters.push_back(f.b);
        if (f.u > .5) std::reverse(masters.begin(), masters.end());
        for (int it = 0; it < iterations; it++) {
            inspect(w, measured, true);
            int base = penalty(measured);
            if (!base) return true;
            vector<Trial> chosen;
            double best = base * 1.e5;
            auto take = [&](int i, int m, V d) {
                v[i].p[m].x += d.x;
                v[i].p[m].y += d.y;
            };
            // Keep track of affected neighbours; favour solutions in the
            // interior of the feasible region over oscillating repairs.
            vector<std::pair<int, int>> guards;
            for (int z : {300, 400, 500, 700, w - stride, w + stride, w - stride / 2, w + stride / 2}) {
                if (z == w || z < 300 || z > 700) continue;
                inspect(z, temp, true);
                guards.emplace_back(z, penalty(temp));
            }
            auto test = [&](const vector<Trial> &edits) {
                int cost = 0;
                for (auto t : edits) {
                    const V old = v[t.coord].p[t.master];
                    const V ref = initial[t.coord].p[t.master];
                    int a = old.x + t.offset.x - ref.x, b = old.y + t.offset.y - ref.y;
                    if (std::abs(a) > reach || std::abs(b) > reach) return;
                    cost += a * a + b * b + t.offset.x * t.offset.x + t.offset.y * t.offset.y;
                }
                if (best < 1.e5 && cost >= best) return;
                for (auto t : edits)
                    take(t.coord, t.master, t.offset);
                inspect(w, temp, true);
                double score = penalty(temp) * 1.e5 + cost;
                if (score < best) {
                    for (auto g : guards) {
                        inspect(g.first, temp, true);
                        int extra = penalty(temp) - g.second;
                        if (extra > 0) score += 2.e4 * extra;
                        if (score >= best) break;
                    }
                }
                if (score < best) {
                    best = score;
                    chosen = edits;
                }
                for (auto t : edits)
                    take(t.coord, t.master, {-t.offset.x, -t.offset.y});
            };
            std::vector<int> ids;
            for (auto h : measured.hits) {
                for (int i : support(h))
                    if (std::find(ids.begin(), ids.end(), i) == ids.end()) ids.push_back(i);
            }
            if (ids.empty()) {
                int c = 0;
                for (int i = 0; i < int(v.size()); i++) {
                    if (!measured.signs[c] || (sign[c] && measured.signs[c] != sign[c])) ids.push_back(i);
                    if (v[i].end) ++c;
                }
            }
            for (int k = 1; k <= reach; k++) {
                for (int m : masters)
                    for (int i : ids) {
                        for (int x = -1; x <= 1; x++)
                            for (int y = -1; y <= 1; y++)
                                if (x || y) test({{i, m, {x * k, y * k}}});
                    }
                if (chosen.empty() || best >= 2.e4) {
                    for (int i : ids)
                        for (int x = -1; x <= 1; x++)
                            for (int y = -1; y <= 1; y++)
                                if (x || y) {
                                    vector<Trial> together;
                                    for (int t : {0, 1, 3, 2})
                                        if (middle || t != 2) together.push_back({i, t, {x * k, y * k}});
                                    test(together);
                                }
                }
                if (!chosen.empty() && best < 2.e4) break;
                if (k == 1 || k == 2 || k == 4 || k == 6) {
                    for (uint32_t pair : measured.hits)
                        for (int m : masters) {
                            int a = pair >> 16, b = pair & 65535;
                            for (int x = -1; x <= 1; x++)
                                for (int y = -1; y <= 1; y++)
                                    if (x || y) {
                                        V d{x * k, y * k}, r{-d.x, -d.y};
                                        auto left = support(uint32_t(a) << 16 | uint32_t(a));
                                        auto right = support(uint32_t(b) << 16 | uint32_t(b));
                                        vector<Trial> edits;
                                        for (int j : left)
                                            edits.push_back({j, m, d});
                                        test(edits);
                                        for (int j : right)
                                            edits.push_back({j, m, r});
                                        test(edits);
                                        edits.clear();
                                        for (int j : right)
                                            edits.push_back({j, m, d});
                                        test(edits);
                                    }
                        }
                    if (!chosen.empty() && best < 2.e4) break;
                }
            }
            if (chosen.empty()) return false;
            for (auto t : chosen)
                take(t.coord, t.master, t.offset);
        }
        inspect(w, measured, true);
        return !penalty(measured);
    }
    int fix(int step, int max_delta, int passes) {
        stride = step;
        int edits = 0;
        for (int round = 0; round < passes; round++) {
            int problems = 0;
            for (int w : {400, 300, 700, 500}) {
                if (w == 500 && !middle) continue;
                inspect(w, measured, true);
                if (penalty(measured)) {
                    problems++;
                    edits++;
                    if (!correction(w, 18, max_delta)) return -w;
                }
            }
            for (int w = 300 + step; w < 700; w += step) {
                if (w == 400 || (w == 500 && middle)) continue;
                inspect(w, measured, true);
                if (penalty(measured)) {
                    problems++;
                    edits++;
                    if (!correction(w, 12, max_delta)) return -w;
                }
            }
            if (!problems) return edits;
        }
        return -1;
    }
};
} // namespace clearance
