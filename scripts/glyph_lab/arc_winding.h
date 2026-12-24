#pragma once
#include "arc_clearance.h"
namespace arcs {
using namespace compact;
using clearance::Curve;
using clearance::Vec;
inline vector<int> direction(const Shape &source) {
    vector<int> signs;
    double sum = 0;
    cubics(source, [&](bool first, bool line, const Masters &a, const Masters &b, const Masters &c,
                       const Masters &d, bool last) {
        auto pt = [](const Masters &m) { return Vec{m[0].x, m[0].y}; };
        if (first) sum = 0;
        sum += Curve{pt(a), pt(b), pt(c), pt(d), line}.area();
        if (last) {
            check(sum != 0, "source has zero winding");
            signs.push_back((sum > 0) - (sum < 0));
        }
    });
    return signs;
}
} // namespace arcs
