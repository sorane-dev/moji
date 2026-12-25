// Synthetic ring. One large edit crosses the cyclic origin. Two
// smaller compatible edits are better together for the first objective.
#include "arc_worker.h"
namespace {
using namespace arc_work;
#include "arc_splice.h"
} // namespace
int main() {
    Outline base(12);
    for (int i = 0; i < 12; i++) {
        base[i].data[0] = {100 * i, 0};
        base[i].flags = 1;
    }
    base.back().flags |= 128;
    vector<Outline> rings(4, base);
    for (int i : {11, 0, 1})
        rings[1][i].data[0].y = 20;
    for (int i : {10, 11})
        rings[2][i].data[0].y = 20;
    for (int i : {1, 2})
        rings[3][i].data[0].y = 20;
    Splice splice;
    for (int weight : {1, 5}) {
        auto cost = [&](const Outline &p) {
            int gain = 0;
            for (const auto &v : p)
                if (v.data[0].y) gain += v.data[0].x ? 1 : weight;
            return 30. - gain;
        };
        const auto &r = splice.choose(rings, 0, false, cost);
        check(r.size() == 12 && cost(r) == (weight == 1 ? 26. : 23.), "wrong circular optimum");
        int start = r[0].data[0].x / 100;
        for (int i = 0; i < 12; i++) {
            check(r[i].data[0].x == 100 * ((start + i) % 12), "lost order");
            check(r[i].flags == (i == 11 ? 129 : 1), "lost contour marker");
        }
    }
    auto tied = [](const Outline &) { return 0.; };
    check(&splice.choose(rings, 0, false, tied) == &rings[0], "changed tied result");
}
