// Constrain local collisions after transferring learned motion to a new
// point basis. Keep the static master and all unaffected points fixed.
#include "compact_stream.h"
#include "compact_health.h"
#include <iostream>
#include <omp.h>

namespace {
using namespace compact;
using pan_curves::Cubic;
using Vec = pan_curves::P;
struct Position {
    const Outline &pts;
    int a, b;
    double t;
    double scale;
    bool quantized = false;
    Position(const Outline &p, int units, double weight) : pts(p), scale(16384. / units) {
        if (weight < 400) {
            a = 1;
            b = 0;
            t = (400. - weight) / 100;
        } else if (weight <= 500) {
            a = 2;
            b = 0;
            t = (weight - 400.) / 100;
        } else {
            a = 3;
            b = 2;
            t = (weight - 500.) / 200;
        }
    }
    Vec at(int i) const {
        const auto &p = pts[i].data;
        double u = b ? 1 - t : 0;
        auto offset = [&](int x, int y) {
            double v = t * x + u * y;
            return quantized ? std::round(64 * v) / 64. : v;
        };
        return {(p[0].x + offset(p[a].x, p[b].x)) * scale, (p[0].y + offset(p[a].y, p[b].y)) * scale};
    }
};
inline bool on(const Outline &o, int i) {
    return o[i].flags & 1;
}
inline bool end(const Outline &o, int i) {
    return o[i].flags & 128;
}
struct Link {
    int previous, next, following;
};
struct Constraint {
    int i, j;
    bool consecutive;
    vector<int> support;
};
struct Solver {
    qcheck::Inspect inspector;
    qcheck::State base, live;
    vector<Link> links;
    int units;
    bool linear = false;
    explicit Solver(int upem) : units(upem) {}
    void inspect(const Outline &p, int w, qcheck::State &state) {
        Position f(p, units, w);
        inspector.read(
            state, int(p.size()), [&](int i) { return f.at(i); }, [&](int i) { return on(p, i); },
            [&](int i) { return end(p, i); });
    }
    void prepare(const Outline &p) {
        links.resize(p.size());
        int start = 0;
        for (int last = 0; last < int(p.size()); last++) {
            if (!end(p, last)) continue;
            for (int i = start; i <= last; i++) {
                int prev = i == start ? last : i - 1, next = i == last ? start : i + 1;
                links[i] = {prev, next, next};
            }
            for (int i = start; i <= last; i++) {
                int next = links[i].next;
                if (on(p, next) && !on(p, links[next].next)) links[i].following = links[next].next;
            }
            start = last + 1;
        }
    }
    Constraint constraint(const Outline &p, uint32_t pair) const {
        int i = pair >> 16, j = pair & 65535;
        if (links[j].following == i) std::swap(i, j);
        Constraint c{i, j, links[i].following == j, {}};
        for (int k : {i, j}) {
            auto add = [&](int v) {
                if (std::find(c.support.begin(), c.support.end(), v) == c.support.end())
                    c.support.push_back(v);
            };
            add(k);
            add(links[k].next);
            if (!on(p, k)) add(links[k].previous);
        }
        return c;
    }
    Cubic curve(const Position &q, int i) const {
        auto [prev, next, following] = links[i];
        Vec b = q.at(i), c = q.at(next);
        if (on(q.pts, i)) return {b, b, c, c, true};
        Vec a = q.at(prev);
        if (!on(q.pts, prev)) a = (a + b) * .5;
        if (!on(q.pts, next)) c = (b + c) * .5;
        return {a, (a + b * 2.) * (1. / 3.), (c + b * 2.) * (1. / 3.), c, false};
    }
    bool conflict(const Outline &p, const Constraint &c, double w, int precision = 0) const {
        Position q(p, units, w);
        if (linear && w > 400) {
            constexpr double knee = 4735. / 16384.;
            q.a = 3;
            q.b = 0;
            q.t = w <= 500 ? knee * (w - 400) / 100 : knee + (1. - knee) * (w - 500) / 200;
        }
        if (precision) {
            q.quantized = true;
            q.t = std::clamp(q.t + (precision - 2) * 0.00008, 0., 1.);
        }
        auto a = curve(q, c.i), b = curve(q, c.j);
        if (a.a == a.d || b.a == b.d) return true;
        if (c.i == c.j) return false;
        return pan_curves::conflict(a, b, c.consecutive);
    }
    // Find the smallest integer change to the two incident segments.
    // Test single controls as well as coordinated motion towards their
    // mean. A common translation exactly restores their original spacing.
    void adjust(Outline &pts, const Constraint &c, int w, int pass, bool replay = false) const {
        if (!replay && !conflict(pts, c, w)) return;
        int m = w < 400 ? 1 : linear ? 3 : w <= 550 ? 2 : 3;
        const int n = c.support.size();
        array<V, 6> old{}, best{};
        double meanX = 0, meanY = 0;
        for (int i = 0; i < n; i++) {
            V d = pts[c.support[i]].data[m];
            meanX += d.x;
            meanY += d.y;
            old[i] = d;
        }
        meanX /= n;
        meanY /= n;
        double cost = 1e30;
        auto test = [&](const array<V, 6> &candidate) {
            double loss = 0;
            for (int i = 0; i < n; i++) {
                double x = old[i].x - candidate[i].x, y = old[i].y - candidate[i].y;
                loss += x * x + y * y;
            }
            if (loss >= cost || loss == 0) return;
            for (int i = 0; i < n; i++)
                pts[c.support[i]].data[m] = candidate[i];
            if (conflict(pts, c, w)) return;
            if (replay) {
                // A correction for one bad sample must clear the same
                // contact on the rest of that master's interpolation span.
                for (int z = m == 1 ? 300 : 401; z <= (m == 1 ? 399 : 700); z++) {
                    for (int precision = 0; precision <= 3; ++precision)
                        if (conflict(pts, c, z, precision)) return;
                }
            }
            cost = loss;
            best = candidate;
        };
        auto trial = old;
        for (int step = 1; step <= 24; ++step) {
            double s = double(step) / 24;
            for (int i = 0; i < n; i++) {
                trial[i] = {int(std::round(old[i].x + s * (meanX - old[i].x))),
                            int(std::round(old[i].y + s * (meanY - old[i].y)))};
            }
            test(trial);
        }
        if (pass <= 4) {
            int r = std::min(9, std::max(2, int(std::sqrt(std::min(100., cost)))));
            for (int i = 0; i < n; i++) {
                trial = old;
                for (int x = -r; x <= r; x++)
                    for (int y = -r; y <= r; y++) {
                        if (x * x + y * y >= cost) continue;
                        trial[i] = {old[i].x + x, old[i].y + y};
                        test(trial);
                    }
            }
        }
        if (cost > 1e28) {
            for (int i = 0; i < n; i++)
                best[i] = {int(std::round(meanX)), int(std::round(meanY))};
        }
        for (int i = 0; i < n; i++)
            pts[c.support[i]].data[m] = best[i];
    }
    int replay(Outline &p, const vector<std::pair<int, uint32_t>> &list, bool lean, int level) {
        if (list.empty()) return 0;
        prepare(p);
        linear = lean;
        // Coalesce repeated reports of the same pair over a weight interval.
        vector<std::pair<int, uint32_t>> active;
        for (auto hit : list) {
            int m = hit.first < 400 ? 1 : lean ? 3 : hit.first <= 550 ? 2 : 3;
            auto other = std::find_if(active.begin(), active.end(), [&](const auto &v) {
                int target = v.first < 400 ? 1 : lean ? 3 : v.first <= 550 ? 2 : 3;
                return v.second == hit.second && target == m;
            });
            if (other == active.end())
                active.push_back(hit);
            else if (std::abs(other->first - 400) < std::abs(hit.first - 400))
                *other = hit;
        }
        for (const auto &hit : active) {
            auto c = constraint(p, hit.second);
            adjust(p, c, hit.first, level, true);
        }
        return int(active.size());
    }
    int solve(Outline &p, int step) {
        if (p.empty()) return 0;
        inspect(p, 400, base);
        if (!base.area) return 0;
        int edits = 0;
        for (int pass = 0; pass < 16; pass++) {
            bool clean = true;
            for (int w = 300; w <= 700; w += step) {
                if (w == 400) continue;
                inspect(p, w, live);
                if (live.signs != base.signs) return -2;
                for (auto pair : live.hits) {
                    if (std::binary_search(base.hits.begin(), base.hits.end(), pair)) continue;
                    if (!edits) prepare(p);
                    clean = false;
                    ++edits;
                    adjust(p, constraint(p, pair), w, pass);
                }
            }
            if (clean) return edits;
        }
        return -1;
    }
};
} // namespace

int main(int argc, char **argv) {
    if (argc != 4 && argc != 7) {
        std::cerr << "usage: compact_tune IN.bgv OUT.bgv STEP [PAIRS KEEP LEVEL]\n";
        return 2;
    }
    Reader in(argv[1]);
    const int units = in.size(), n = in.size(), step = std::stoi(argv[3]);
    check(n > 0 && n < 65536 && step > 0 && 100 % step == 0, "invalid size");
    vector<Outline> data(n);
    read_outlines(in, data);
    vector<vector<std::pair<int, uint32_t>>> contacts(n);
    vector<uint8_t> keep(n, 1);
    int level = 0;
    if (argc == 7) {
        std::ifstream report(argv[4]);
        int gid, w;
        uint32_t code;
        while (report >> gid >> w >> code) {
            check(gid >= 0 && gid < n && w >= 300 && w <= 700 && w != 400, "bad collision input");
            check((code & 65535) < data[gid].size() && (code >> 16) < data[gid].size(), "bad edge");
            contacts[gid].emplace_back(w, code);
        }
        check(report.eof(), "unreadable report");
        if (string(argv[5]) != "ALL") {
            std::ifstream mask(argv[5], std::ios::binary);
            mask.read(reinterpret_cast<char *>(keep.data()), n);
            check(mask.good() && mask.peek() == EOF, "truncated mask");
        }
        level = std::stoi(argv[6]);
    }
    vector<string> out(n);
    vector<int> edits(n);
    auto start = omp_get_wtime();
#pragma omp parallel
    {
        Solver solver(units);
#pragma omp for schedule(dynamic, 32)
        for (int i = 0; i < n; ++i) {
            edits[i] = argc == 7 ? solver.replay(data[i], contacts[i], !keep[i], level)
                                 : solver.solve(data[i], step);
            out[i] = record(data[i]);
        }
    }
    save(argv[2], units, out);
    std::ofstream mask(string(argv[2]) + ".mask", std::ios::binary);
    for (int v : edits)
        mask.put(char(v != 0));
    std::ofstream file(string(argv[2]) + ".tune.tsv");
    file << "gid\tedits\n";
    int failed = 0, touched = 0;
    for (int i = 0; i < n; ++i)
        if (edits[i]) {
            file << i << '\t' << edits[i] << '\n';
            failed += edits[i] < 0;
            touched++;
        }
    std::cout << n << " glyphs, adjusted " << touched << " unresolved " << failed << " "
              << omp_get_wtime() - start << " s\n";
}
