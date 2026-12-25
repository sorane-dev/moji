// Shared measurements on aligned FreeType masks.
#pragma once
#include <algorithm>
#include <cstdint>
#include <stdexcept>
#include <vector>

namespace fit {
using Byte = uint8_t;
constexpr int missing = 65535;

struct Mask {
    int x = 0, y = 0, w = 0, h = 0;
    unsigned ink = 0;
    Byte counters = 0;
    std::vector<Byte> pixels;
};

struct Run {
    int start, end, label;
};

// Count enclosed 4-connected white components at alpha < 128.
// Label all runs touching the outside as part of component zero.
inline Byte count_white(const Mask &m) {
    thread_local std::vector<int> parent;
    thread_local std::vector<Run> previous, current;
    previous.clear();
    parent.clear();
    parent.push_back(0);
    int count = 0;
    auto root = [](int id) {
        while (parent[id] != id) {
            parent[id] = parent[parent[id]];
            id = parent[id];
        }
        return id;
    };
    for (int y = 0; y < m.h; ++y) {
        current.clear();
        const auto *line = m.pixels.data() + y * m.w;
        size_t i = 0;
        for (int x = 0; x < m.w;) {
            while (x < m.w && line[x] >= 128)
                ++x;
            if (x == m.w) break;
            const int left = x;
            while (x < m.w && line[x] < 128)
                ++x;
            while (i < previous.size() && previous[i].end <= left)
                ++i;
            int id = (!left || !y || x == m.w || y + 1 == m.h) ? 0 : -1;
            for (size_t j = i; j < previous.size() && previous[j].start < x; ++j) {
                int top = root(previous[j].label);
                if (id < 0)
                    id = top;
                else if (top != id) {
                    parent[std::max(id, top)] = std::min(id, top);
                    id = std::min(id, top);
                    --count;
                }
            }
            if (id < 0) {
                id = int(parent.size());
                parent.push_back(id);
                ++count;
            }
            current.push_back({left, x, id});
        }
        current.swap(previous);
    }
    if (count < 0 || count > 254) throw std::runtime_error("counter count out of bounds");
    return Byte(count);
}

inline uint16_t overlap(const Mask &a, const Mask &b) {
    if (!a.ink || !b.ink) return missing;
    if (&a == &b) return 65534;
    const int x = std::max(a.x, b.x);
    const int width = std::min(a.x + a.w, b.x + b.w) - x;
    unsigned common = 0;
    if (width > 0) {
        for (int y = std::max(a.y, b.y); y < std::min(a.y + a.h, b.y + b.h); ++y) {
            const auto *p = a.pixels.data() + (y - a.y) * a.w + (x - a.x);
            const auto *q = b.pixels.data() + (y - b.y) * b.w + (x - b.x);
            unsigned sum = 0;
#pragma omp simd reduction(+ : sum)
            for (int j = 0; j < width; ++j)
                sum += std::min(p[j], q[j]);
            common += sum;
        }
    }
    const auto total = a.ink + b.ink - common;
    return uint16_t((uint64_t(common) * 65534 + total / 2) / total);
}

} // namespace fit
