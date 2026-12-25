// Re-encode the same closed paths without changing any point, curve,
// contour orientation or variation delta. Find cyclic origins jointly;
// optionally try another drawing order. No per-point instructions.
// Only accept a candidate when the actual serialized tables are smaller.
#include "compact_codec.h"
#include <iostream>
#include <omp.h>
#include <tuple>
#include <climits>
using namespace compact_codec;
namespace {
struct Location {
    int previous, next, flag, wide, bytes;
    int base, price, back;
};
struct Ring {
    int first, end;
    double x, y;
};
int width(int v) {
    return (v != 0) + (v < -255 || v > 255);
}
int bytes(V a, V b) {
    return width(a.x - b.x) + width(a.y - b.y);
}
int kind(int v) {
    return !v ? 1 : std::abs(v) > 255 ? 0 : v < 0 ? 2 : 3;
}
int pattern(int on, V a, V b) {
    return (on & 1) * 16 + kind(a.x - b.x) + 4 * kind(a.y - b.y);
}
int repeated(int a, int b, int c) {
    return a == b && b == c;
}
int transition(int a, int b) {
    return __builtin_popcount(unsigned(a ^ b));
}
int wideBits(const Vertex &v, bool middle) {
    int flags = 0;
    for (int j = 1; j <= 3; j++)
        if (j != 2 || middle) {
            V q = v.data[j];
            flags = (flags << 2) + (q.x > 127 || q.x < -128) + 2 * (q.y > 127 || q.y < -128);
        }
    return flags;
}
// Compare multisets of cyclic records. This is independent of the
// path search above and includes off-curve flags and all three deltas.
vector<string> canonical(const Outline &p) {
    vector<string> keys;
    for (int i = 0, start = 0; i < int(p.size()); i++)
        if (p[i].flags & 128) {
            Outline ring(p.begin() + start, p.begin() + i + 1);
            ring.back().flags &= 1;
            string seq = record(ring).substr(4);
            int n = seq.size();
            seq += seq;
            int best = 0;
            for (int a = 17; a < n; a += 17)
                if (seq.compare(a, n, seq, best, n) < 0) best = a;
            keys.push_back(seq.substr(best, n));
            start = i + 1;
        }
    std::sort(keys.begin(), keys.end());
    return keys;
}
struct Solver {
    vector<Location> loc;
    vector<Ring> rings;
    vector<int> path;
    int peak;
    bool middle;
    int size(const Outline &p) const {
        Glyph g;
        encode_glyph(p, g);
        return int(g.glyf.size() + variations(p, peak, middle, 0.).size());
    }
    void index(const Outline &p) {
        int n = p.size();
        rings.clear();
        loc.resize(n);
        for (int a = 0, end = 0; end < n; end++)
            if (p[end].flags & 128) {
                check(end > a, "one-point contour");
                double sx = 0, sy = 0;
                for (int i = a; i <= end; i++) {
                    auto &s = loc[i];
                    s.previous = i == a ? end : i - 1;
                    s.next = i == end ? a : i + 1;
                    s.wide = wideBits(p[i], middle);
                    V b = p[i].data[0], prev = p[s.previous].data[0];
                    s.flag = pattern(p[i].flags, prev, b);
                    s.bytes = bytes(prev, b);
                    sx += b.x;
                    sy += b.y;
                }
                rings.push_back({a, end + 1, sx / (end + 1 - a), sy / (end + 1 - a)});
                a = end + 1;
            }
        path.resize(rings.size());
        std::iota(path.begin(), path.end(), 0);
        for (auto &s : loc) {
            const auto &prev = loc[s.previous];
            const auto &next = loc[s.next];
            const auto &left = loc[prev.previous];
            const auto &right = loc[next.next];
            // A repeated run emits only the first two flags. Replacing a
            // single flag affects at most three equal-flag triples.
            s.base = 4 * (-s.bytes + repeated(left.flag, prev.flag, s.flag) +
                          repeated(prev.flag, s.flag, next.flag) + repeated(s.flag, next.flag, right.flag));
        }
    }
    int order(const Outline &p, Outline &output, int run) {
        int best = -1, last = -1;
        for (int at : path) {
            const Ring &r = rings[at];
            int start = last < 0 ? -1 : rings[last].first, end = last < 0 ? 0 : rings[last].end;
            best = r.first;
            for (int i = r.first; i < r.end; i++) {
                auto &s = loc[i];
                const auto &nx = loc[s.next];
                int right = loc[nx.next].flag;
                const V b = p[i].data[0];
                int enter = s.base - run * transition(loc[s.previous].wide, s.wide);
                int price = INT_MAX / 2;
                int winner = -1;
                for (int j = start; j < end; j++) {
                    const int k = j < 0 ? -1 : loc[j].previous;
                    const V a = k < 0 ? V{} : p[k].data[0];
                    const int prev = k < 0 ? -1 : loc[k].flag;
                    int f = pattern(p[i].flags, a, b);
                    int saving = repeated(f, nx.flag, right);
                    int cost = 4 * bytes(a, b);
                    if (k >= 0) {
                        saving += repeated(prev, f, nx.flag) + repeated(loc[loc[k].previous].flag, prev, f);
                        cost += loc[j].price + run * transition(loc[k].wide, s.wide);
                    }
                    cost -= 4 * saving;
                    if (cost < price) {
                        price = cost;
                        winner = j;
                    }
                }
                s.back = winner;
                s.price = price + enter;
                if (s.price < loc[best].price) best = i;
            }
            last = at;
        }
        if (best < 0) {
            output.clear();
            return 0;
        }
        int result = loc[best].price;
        int dest = p.size();
        output.resize(dest);
        for (auto it = path.rbegin(); it != path.rend(); ++it) {
            const Ring &r = rings[*it];
            check(best >= r.first && best < r.end, "origin outside contour");
            int k = best;
            dest -= r.end - r.first;
            for (int i = 0; i < r.end - r.first; i++) {
                auto &v = output[dest + i];
                v = p[k];
                v.flags = (v.flags & 1) | (i + r.first + 1 == r.end ? 128 : 0);
                k = loc[k].next;
            }
            best = loc[best].back;
        }
        check(!dest && best == -1, "missing contour");
        return result;
    }
    // Estimate an inexpensive contour sequence by extending the path
    // from its current end. Recompute the origins jointly afterwards.
    void greedy(const Outline &p, int run, int first) {
        int end = -1;
        std::iota(path.begin(), path.end(), 0);
        for (int i = 0; i < int(path.size()); i++) {
            int best = INT_MAX, pick = -1, next = -1;
            auto a = end < 0 ? V{} : p[end].data[0];
            for (int j = i; j < int(path.size()); j++) {
                if (i == 0 && first >= 0 && path[j] != first) continue;
                const auto &r = rings[path[j]];
                for (int k = r.first; k < r.end; k++) {
                    auto &s = loc[k];
                    int v =
                        4 * bytes(a, p[k].data[0]) + s.base - run * transition(loc[s.previous].wide, s.wide);
                    if (end >= 0) v += run * transition(loc[end].wide, s.wide);
                    if (v < best) {
                        best = v;
                        pick = j;
                        next = s.previous;
                    }
                }
            }
            std::swap(path[i], path[pick]);
            end = next;
        }
    }
    // Search inter-contour moves and start points together. The lower
    // bound for each remaining contour offsets the bias towards taking
    // all the cheap moves first. The beam bounds time and scratch space.
    // Only the exact encoder can authorize a changed ordering.
    bool beam(const Outline &p, int run, int width) {
        const int n = p.size(), m = rings.size();
        if (m < 3 || m > 63 || n > 600) return false;
        struct Entry {
            int price, from, point, ring;
            uint64_t used;
            bool operator<(const Entry &b) const {
                return std::tie(price, used, point, from) < std::tie(b.price, b.used, b.point, b.from);
            }
        };
        vector<int> edge((n + 1) * n);
        for (const auto &r : rings) {
            int cheap = INT_MAX;
            for (int i = r.first; i < r.end; i++) {
                const auto &s = loc[i];
                const auto &nx = loc[s.next];
                const int right = loc[nx.next].flag;
                const int enter = s.base - run * transition(loc[s.previous].wide, s.wide);
                for (int k = -1; k < n; k++) {
                    if (k >= r.first && k < r.end) continue;
                    V a = k < 0 ? V{} : p[k].data[0], b = p[i].data[0];
                    int f = pattern(p[i].flags, a, b);
                    int v = enter + 4 * (bytes(a, b) - repeated(f, nx.flag, right));
                    if (k >= 0) {
                        v += run * transition(loc[k].wide, s.wide);
                        v -= 4 * (repeated(loc[k].flag, f, nx.flag) +
                                  repeated(loc[loc[k].previous].flag, loc[k].flag, f));
                    }
                    edge[(k + 1) * n + i] = v;
                    cheap = std::min(cheap, v);
                }
            }
            for (int k = -1; k < n; k++)
                for (int i = r.first; i < r.end; i++)
                    edge[(k + 1) * n + i] -= cheap;
        }
        vector<Entry> states = {{0, -1, -1, -1, 0}}, buf;
        buf.reserve(n * width);
        states.reserve(m * width + 1);
        for (int depth = 0, first = 0; depth < m; depth++) {
            buf.clear();
            for (int j = first; j < int(states.size()); j++) {
                auto s = states[j];
                int base = (s.point < 0 ? 0 : loc[s.point].previous + 1) * n;
                for (int k = 0; k < m; k++) {
                    uint64_t mask = uint64_t(1) << k;
                    if (s.used & mask) continue;
                    const Ring &r = rings[k];
                    for (int i = r.first; i < r.end; i++)
                        buf.push_back({s.price + edge[base + i], j, i, k, s.used | mask});
                }
            }
            first = states.size();
            // Extract the best unfinished paths. Paths with identical
            // visited rings and last point have the same continuation.
            int stop = std::min(int(buf.size()), 2 * width);
            if (stop < int(buf.size())) std::nth_element(buf.begin(), buf.begin() + stop, buf.end());
            std::sort(buf.begin(), buf.begin() + stop);
            for (int j = 0; j < stop && int(states.size()) - first < width; j++) {
                bool known = false;
                for (int i = first; i < int(states.size()); i++)
                    if (buf[j].used == states[i].used && buf[j].point == states[i].point) {
                        known = true;
                        break;
                    }
                if (!known) states.push_back(buf[j]);
            }
            check(int(states.size()) > first, "empty path");
            if (depth == m - 1) {
                for (int k = m - 1, j = first; k >= 0; k--) {
                    path[k] = states[j].ring;
                    j = states[j].from;
                }
            }
        }
        return true;
    }
    array<int, 4> improve(Outline &p, int mode) {
        if (p.empty()) return {};
        index(p);
        Outline opt, trial, candidate;
        int before = size(p), after = before, winner = 0, policy = 0;
        auto accept = [&](const Outline &c, int i, int run) {
            int b = size(c);
            if (b < after) {
                after = b;
                opt = c;
                winner = i + 1;
                policy = run;
            }
        };
        for (int run : {3, 0, 5}) {
            if (run != 3 && !(mode & 2)) continue;
            std::iota(path.begin(), path.end(), 0);
            int cost = INT_MAX, best = 0;
            for (int i = 0; i < ((mode & 1) ? 8 : 1); i++) {
                if (i == 2 || i == 4 || i == 6)
                    std::sort(path.begin(), path.end(), [&](int l, int r) {
                        const auto &a = rings[l];
                        const auto &b = rings[r];
                        if (i == 2) return std::tie(a.x, a.y, l) < std::tie(b.x, b.y, r);
                        if (i == 4) return std::tie(a.y, a.x, l) < std::tie(b.y, b.x, r);
                        return std::pair(a.x + a.y, l) < std::pair(b.x + b.y, r);
                    });
                else if (i)
                    std::reverse(path.begin(), path.end());
                int v = order(p, trial, run);
                if (v < cost) {
                    cost = v;
                    best = i;
                    candidate = trial;
                }
            }
            accept(candidate, best, run);
            if ((mode & 4) && rings.size() > 2) {
                for (int i = 8; i < 16; i++) {
                    if (i == 8)
                        std::sort(path.begin(), path.end(), [&](int j, int k) {
                            const Ring &u = rings[j];
                            const Ring &v = rings[k];
                            return std::pair(u.x - u.y, j) < std::pair(v.x - v.y, k);
                        });
                    else if (i % 2 == 0)
                        greedy(p, run, i == 10 ? -1 : i == 12 ? 0 : int(rings.size()) - 1);
                    else
                        std::reverse(path.begin(), path.end());
                    int v = order(p, trial, run);
                    if (v < cost) {
                        cost = v;
                        best = i;
                        candidate = trial;
                    }
                }
                if (best >= 8) accept(candidate, best, run);
            }
            if ((mode & 8) && rings.size() > 2 && run == 3) {
                // Check every starting ring. Prefer a new arrangement
                // only if the encoded size improves over the original.
                for (int j = 0; j < int(rings.size()); j++) {
                    greedy(p, run, j);
                    int v = order(p, trial, run);
                    if (v < cost) {
                        cost = v;
                        best = 16 + j;
                        candidate = trial;
                    }
                }
                if (best >= 16) accept(candidate, best, run);
            }
            if ((mode & 16) && beam(p, run, 10)) {
                order(p, trial, run);
                accept(trial, 1000, run);
            }
        }
        if (winner) {
            check(opt.size() == p.size() && canonical(opt) == canonical(p),
                  "changed master in cyclic packing");
            p.swap(opt);
        }
        return {before, after, winner, policy};
    }
};
} // namespace
int main(int argc, char **argv) {
    if (argc != 7) {
        std::cerr << "usage: arc_order SOURCE.bgv MID.keep PEAK MODE OUT.bgv STATS.tsv\n";
        return 2;
    }
    Reader r(argv[1]);
    int units = r.size(), n = r.size(), peak = std::stoi(argv[3]), mode = std::stoi(argv[4]);
    check(units == 4096 && n > 0 && n <= 65535 && peak > 0 && peak < 16384 && mode >= 0 && mode <= 31,
          "invalid arguments");
    vector<Outline> input(n);
    read_outlines(r, input);
    std::ifstream mask(argv[2], std::ios::binary);
    vector<uint8_t> flags(n);
    mask.read(reinterpret_cast<char *>(flags.data()), n);
    check(mask.good() && mask.peek() == EOF, "midpoint mask");
    double start = omp_get_wtime();
    vector<string> records(n);
    vector<array<int, 4>> log(n);
    int before = 0, after = 0, changed = 0;
#pragma omp parallel reduction(+ : changed, before, after)
    {
        Solver work;
        work.peak = peak;
#pragma omp for schedule(dynamic, 16)
        for (int i = 0; i < n; i++) {
            check(flags[i] <= 1, "invalid midpoint");
            work.middle = flags[i];
            auto &a = log[i];
            a = work.improve(input[i], mode);
            before += a[0];
            after += a[1];
            changed += a[1] < a[0];
            records[i] = record(input[i]);
        }
    }
    std::ofstream report;
    report.exceptions(std::ios::failbit | std::ios::badbit);
    report.open(argv[6]);
    report << "gid\tbefore\tafter\torder\trun\n";
    for (int i = 0; i < n; i++) {
        report << i;
        for (int v : log[i])
            report << '\t' << v;
        report << '\n';
    }
    save(argv[5], units, records);
    std::cout << changed << "/" << n << " improved, " << before - after << " bytes saved in "
              << omp_get_wtime() - start << " s\n";
}
