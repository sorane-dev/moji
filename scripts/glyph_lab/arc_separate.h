#pragma once
#include "arc_sweep.h"
#include "arc_clearance.h"

// A second, independent safeguard for very short hooks and joins.
// A contact found by interval subdivision can lie between two adjacent
// sampled weights. Perturb just one of its incident points, then rerun
// the whole test on all intervals. Unresolved glyphs are never selected.
namespace swept {
using namespace compact;
struct Separate {
    Study study;
    struct Change {
        int id = -1, mask = 0, x = 0, y = 0;
        void apply(Outline &p, int sign = 1) const {
            auto &row = p[id];
            for (int k = 1; k < 4; k++) {
                int factor = sign * (((mask >> k) & 1) - (mask & 1));
                row.data[k].x += factor * x;
                row.data[k].y += factor * y;
            }
            if (mask & 1) {
                row.data[0].x += x * sign;
                row.data[0].y += y * sign;
            }
        }
    };
    int fix(Outline &shape, bool middle, clearance::Fixer &nearby, int radius, int attempts) {
        auto issue = study.run(shape, middle);
        for (int i = 0; i < attempts; i++) {
            if (!issue.type) return i;
            if (issue.type == 5 || issue.type == 3) return -issue.type;
            const auto ids = nearby.support((uint32_t(issue.a) << 16) | uint32_t(issue.b));
            const int l = 1 << issue.first, r = 1 << issue.last;
            int masks[] = {l, r, l | r, 15};
            if (issue.t > .5) std::swap(masks[0], masks[1]);
            Change partial;
            int sub = 100000;
            for (int step = 1; step <= radius; step++) {
                for (int m : masks) {
                    if (m == 15 && !study.margin) continue;
                    for (int j : ids) {
                        for (int d : {1, 2})
                            for (int x = -1; x <= 1; x++)
                                for (int y = -1; y <= 1; y++) {
                                    if (x * x + y * y != d) continue;
                                    Change move{j, m, step * x, step * y};
                                    move.apply(shape);
                                    const auto result = study.run(shape, middle);
                                    if (!result.type) return i + 1;
                                    move.apply(shape, -1);
                                    // If two disjoint joins are affected, retain a
                                    // provisional improvement on the first one.
                                    if (step > 2 || result.type == 5 || result.type == 3) continue;
                                    if (result.a == issue.a || result.a == issue.b || result.b == issue.a ||
                                        result.b == issue.b)
                                        continue;
                                    int where = step * 4 + d + (m == (l | r) ? 1 : 0);
                                    if (where < sub) {
                                        sub = where;
                                        partial = move;
                                    }
                                }
                    }
                }
                if (partial.id >= 0) break;
            }
            if (partial.id < 0) return -issue.type;
            partial.apply(shape);
            issue = study.run(shape, middle);
        }
        return issue.type ? -issue.type : attempts;
    }
};
} // namespace swept
