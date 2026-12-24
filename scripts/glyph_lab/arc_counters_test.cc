// Small geometric examples plus a separate flood-fill implementation.
#include "arc_counters.h"
#include <random>
using namespace arc_counters;
namespace {
vector<int> flood(vector<uint8_t> a, int w, int h) {
    vector<int> todo, areas;
    for (int i = 0; i < int(a.size()); i++) {
        if (a[i] >= 128) continue;
        bool edge = false;
        a[i] = 255;
        todo.assign(1, i);
        for (size_t k = 0; k < todo.size(); k++) {
            int p = todo[k], x = p % w, y = p / w;
            if (!x || !y || x == w - 1 || y == h - 1) edge = true;
            auto next = [&](int j) {
                if (a[j] < 128) {
                    a[j] = 255;
                    todo.push_back(j);
                }
            };
            if (x) next(p - 1);
            if (y) next(p - w);
            if (x + 1 < w) next(p + 1);
            if (y + 1 < h) next(p + w);
        }
        if (!edge) areas.push_back(todo.size());
    }
    std::sort(areas.begin(), areas.end());
    return areas;
}
} // namespace
int main() {
    std::mt19937 rng(1029);
    Map a, b;
    Compare q;
    for (int k = 0; k < 1200; k++) {
        int w = 1 + rng() % 22, h = 1 + rng() % 18;
        vector<uint8_t> data(w * h);
        for (auto &p : data)
            p = 126 + rng() % 4;
        a.segment(data.data(), w, h, w, -2, -h + 3, 128);
        auto sorted = a.areas;
        std::sort(sorted.begin(), sorted.end());
        check(sorted == flood(data, w, h), "connectivity");
        vector<uint8_t> large(4 * w * h);
        for (int i = 0; i < 2 * h; i++)
            for (int j = 0; j < 2 * w; j++)
                large[i * 2 * w + j] = data[i / 2 * w + j / 2];
        b.segment(large.data(), w * 2, h * 2, w * 2, -4, 2 * (-h + 3), 128);
        Match r = q.run(b, a, 2);
        check(r.large_matched == r.large && r.large == r.matched && r.matched == int(sorted.size()),
              "projected component");
    }
    a.areas = {4, 4};
    a.spans = {{1, 5, 0, 0}, {6, 10, 0, 1}};
    b.areas = {9};
    b.spans = {{1, 10, 0, 0}};
    auto m = q.run(a, b, 1);
    check(m.original == 2 && m.observed == 1 && m.matched == 1, "merged enclosures");
    b.areas = {4, 4};
    b.spans = {{1, 5, 0, 0}, {11, 15, 0, 1}};
    m = q.run(a, b, 1);
    check(m.original == m.observed && m.matched == 1, "same count at different locations");
    b.areas = {1};
    b.spans = {{1, 2, 0, 0}};
    check(q.run(a, b, 1).matched == 1, "IoU at threshold");
    b.spans = {{5, 6, 0, 0}};
    check(q.run(a, b, 1).matched == 0, "no overlap");
    a.areas = {4, 4};
    a.spans = {{0, 4, 0, 0}, {4, 8, 0, 1}};
    b.areas = {6, 2};
    b.spans = {{0, 2, 0, 1}, {2, 8, 0, 0}};
    check(q.run(a, b, 1).matched == 2, "augmenting path");
}
