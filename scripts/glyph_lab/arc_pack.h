#pragma once
#include "compact_stream.h"
#include <climits>
// Closed contours have no distinguished starting point. Select the
// cyclic permutation of each contour jointly: the start delta in glyf
// is relative to the previous contour's last point, not the origin.
// Contour order, curve direction and all four shapes stay unchanged.
namespace arcs {
using namespace compact;
struct Rotate {
    vector<int> prev, price, back, starts;
    Outline old;
    static int width(int v) { return (v != 0) + (v < -255 || v > 255); }
    static int bytes(V a, V b) { return width(a.x - b.x) + width(a.y - b.y); }
    int apply(Outline &p, bool on_only) {
        int n = p.size();
        if (!n) return 0;
        prev.resize(n);
        price.resize(n);
        back.resize(n);
        starts.clear();
        starts.push_back(0);
        int best = -1;
        for (int i = 0, a = 0; i < n; i++)
            if (p[i].flags & 128) {
                for (int j = a; j <= i; j++)
                    prev[j] = j == a ? i : j - 1;
                best = a;
                const int first = starts.size() == 1 ? -1 : starts[starts.size() - 2];
                for (int j = a; j <= i; j++) {
                    int cand = INT_MAX / 2;
                    int take = -1;
                    if (!on_only || p[j].flags & 1) {
                        V start = p[j].data[0];
                        if (!a)
                            cand = bytes({}, start);
                        else
                            for (int k = first; k < a; k++) {
                                if (price[k] >= cand) continue;
                                int value = price[k] + bytes(p[prev[k]].data[0], start);
                                if (value < cand) {
                                    cand = value;
                                    take = k;
                                }
                            }
                        cand -= bytes(p[prev[j]].data[0], start);
                    }
                    back[j] = take;
                    price[j] = cand;
                    if (price[j] < price[best]) best = j;
                }
                a = i + 1;
                starts.push_back(a);
            }
        int dest = best;
        check(best >= 0 && price[best] < INT_MAX / 4 && starts.back() == n, "bad rotation");
        old = p;
        for (int u = int(starts.size()) - 2; u >= 0; u--) {
            int a = starts[u], b = starts[u + 1], j = dest;
            for (int i = a; i < b; i++) {
                p[i] = old[j];
                p[i].flags = (p[i].flags & 1) + (i + 1 == b ? 128 : 0);
                if (++j == b) j = a;
            }
            dest = back[dest];
        }
        return price[best];
    }
};
} // namespace arcs
