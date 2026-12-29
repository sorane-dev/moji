// Companion to compact_audit --blend. Evaluate the very same normalized
// positions directly from Mincho gvar deltas without FreeType's grid rounding.
#include "compact_health.h"
#include <iostream>

namespace {
struct Point {
    pan_curves::P base, delta[3]{};
    bool on, end;
};
struct Glyph {
    int gid, records;
    std::vector<Point> points;
    int count = 0, first = 0, winding = 0;
    unsigned first_pair = 0;

    void audit() {
        qcheck::Inspect tester;
        qcheck::State base, state;
        // Both faces use 2048 units per em. Snap only once on the
        // 16384 ppem reference grid, at 2^-20 of a reference pixel.
        auto read = [&](int x, qcheck::State &out) {
            const bool multi = records == 3 && x > 0;
            const int mid = 18940;
            const int den = multi ? (x <= mid ? mid : 65536 - mid) : 65536;
            const int a = multi && x > mid ? 65536 - x : std::abs(x);
            const int b = multi && x > mid ? x - mid : 0;
            auto at = [&](int i) {
                const auto &p = points[i];
                const auto v = p.base * den + p.delta[x >= 0] * a + p.delta[2] * b;
                constexpr double scale = 1048576.;
                return pan_curves::P{std::round(v.x * (8 * scale / den)) / scale,
                                     std::round(v.y * (8 * scale / den)) / scale};
            };
            tester.read(out, int(points.size()), at, [&](int i) { return points[i].on; },
                        [&](int i) { return points[i].end; });
        };
        read(0, base);
        for (int x = -65536; x <= 65536; ++x) {
            read(x, state);
            if (state.signs != base.signs) ++winding;
            if (state.has_new(base)) {
                if (!count) {
                    first = x;
                    for (auto pair : state.hits)
                        if (!std::binary_search(base.hits.begin(), base.hits.end(), pair)) {
                            first_pair = pair;
                            break;
                        }
                }
                ++count;
            }
        }
    }
};
} // namespace

int main() {
    std::vector<Glyph> samples;
    int gid, n, records;
    while (std::cin >> gid) {
        if (!(std::cin >> n >> records) || n < 1 || n > 65535 || (records != 2 && records != 3))
            return 2;
        samples.push_back({gid, records, std::vector<Point>(n)});
        for (auto &p : samples.back().points) {
            if (!(std::cin >> p.base.x >> p.base.y >> p.on >> p.end)) return 2;
            for (int j = 0; j < records; ++j)
                if (!(std::cin >> p.delta[j].x >> p.delta[j].y)) return 2;
        }
        if (!samples.back().points.back().end) return 2;
    }
    if (!std::cin.eof() || samples.empty()) return 2;
#pragma omp parallel for schedule(dynamic)
    for (int i = 0; i < int(samples.size()); ++i) samples[i].audit();
    std::cout << "gid\tfirst\tnew_hits\twinding\tpair\n";
    for (const auto &s : samples)
        std::cout << s.gid << '\t' << s.first << '\t' << s.count << '\t' << s.winding << '\t'
                  << (s.first_pair >> 16) << ',' << (s.first_pair & 65535) << '\n';
}
