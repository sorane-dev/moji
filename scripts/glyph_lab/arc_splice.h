// Look inside complex outlines for subpaths where two otherwise good
// fits made different storage decisions. Both end knots remain fixed.
// Rank replacements by measuring the complete contour on five weights.
// Try disjoint improvements together, then retest the actual combined
// loop. The usual whole-glyph polishing and continuous sweep still run.
struct Edit {
    int start = 0, span = 0;
    double saving = 0;
    Outline patch;
};
struct Splice {
    static int distance(const Vertex &a, const Vertex &b, bool middle) {
        if ((a.flags ^ b.flags) & 1) return 10000;
        int d = 0;
        for (int k : {0, 1, 3, 2})
            if (k != 2 || middle) {
                auto x = arcs::Polish::value(a, k), y = arcs::Polish::value(b, k);
                d = std::max({d, std::abs(x.x - y.x), std::abs(x.y - y.y)});
            }
        return d;
    }
    struct Match {
        int a, b;
    };
    vector<Match> joints;
    vector<Edit> edits;
    vector<int> starts;
    Outline trial, result;
    // Positions are measured at 4096 units per em.
    static constexpr int threshold = 18;
    bool endpoints(const Outline &a, const Outline &b, bool mid) {
        joints.clear();
        int n = a.size(), m = b.size(), wrap = 0;
        for (int i = 0; i < n; i++) {
            if (!(a[i].flags & 1)) continue;
            int nearest = -1, best = threshold;
            for (int j = 0; j < m; j++) {
                if (!(b[j].flags & 1)) continue;
                auto u = a[i].data[0], v = b[j].data[0];
                if (std::abs(u.x - v.x) > best || std::abs(u.y - v.y) > best) continue;
                int d = distance(a[i], b[j], mid);
                if (d < best) {
                    best = d;
                    nearest = j;
                }
            }
            if (nearest >= 0) joints.push_back({i, nearest});
        }
        if (joints.size() < 2) return false;
        int prev = joints.back().b;
        for (auto p : joints) {
            if (p.b == prev) return false;
            wrap += p.b < prev;
            prev = p.b;
        }
        return wrap == 1;
    }
    // Preserve the first point when possible. A replacement spanning
    // the original origin sets the next cyclic start.
    void apply(const Outline &base, int pivot) {
        trial.clear();
        int n = base.size(), j = pivot;
        while (j < pivot + n) {
            int at = j % n;
            trial.push_back(base[at]);
            trial.back().flags &= 1;
            int e = starts[at];
            if (e < 0) {
                j++;
                continue;
            }
            auto &p = edits[e];
            trial.insert(trial.end(), p.patch.begin(), p.patch.end());
            j += p.span;
        }
        check(j == pivot + n, "overlapping local edits");
        trial.back().flags |= 128;
    }
    template <class Value>
    void generate(const Outline &a, const Outline &b, bool mid, double before, Value score) {
        if (!endpoints(a, b, mid)) return;
        int n = a.size(), m = b.size();
        for (size_t i = 0; i < joints.size(); i++) {
            Match l = joints[i], r = joints[(i + 1) % joints.size()];
            int h = (r.a - l.a + n) % n, k = (r.b - l.b + m) % m;
            if ((h == 1 && k == 1) || k > h + 2 || n - h + k < 3) continue;
            if (h == k) {
                bool similar = true;
                for (int t = 1; t < h; t++) {
                    int d = distance(a[(l.a + t) % n], b[(l.b + t) % m], mid);
                    if (d) {
                        similar = false;
                        break;
                    }
                }
                if (similar) continue;
            }
            Outline patch;
            for (int t = 1; t < k; t++) {
                patch.push_back(b[(l.b + t) % m]);
                patch.back().flags &= 1;
            }
            // Deduplicate proposals from equivalent alternatives.
            bool same = false;
            for (auto &e : edits) {
                if (e.start != l.a || e.span != h || e.patch.size() != patch.size()) continue;
                same = std::equal(e.patch.begin(), e.patch.end(), patch.begin(),
                                  [&](const auto &x, const auto &y) { return !distance(x, y, mid); });
                if (same) break;
            }
            if (same) continue;
            starts[l.a] = edits.size();
            edits.push_back({l.a, h, 0, std::move(patch)});
            apply(a, l.a + h > n ? l.a : 0);
            starts[l.a] = -1;
            double saving = before - score(trial);
            if (saving > .025)
                edits.back().saving = saving;
            else
                edits.pop_back();
        }
    }
    template <class Value>
    const Outline &choose(const vector<Outline> &rings, size_t index, bool mid, Value score) {
        const Outline &base = rings[index];
        int n = base.size();
        if (n < 4) return base;
        starts.assign(n, -1);
        edits.clear();
        double old = score(base);
        for (size_t j = 0; j < rings.size(); j++)
            if (index != j) generate(base, rings[j], mid, old, score);
        if (edits.empty()) return base;
        // Maximum total gain for compatible intervals on a circle.
        // At most one chosen interval can straddle the original start.
        vector<vector<int>> byStart(n);
        vector<int> crossing = {-1};
        for (int i = 0; i < int(edits.size()); i++) {
            const auto &e = edits[i];
            if (e.start + e.span > n)
                crossing.push_back(i);
            else
                byStart[e.start].push_back(i);
        }
        vector<double> gain(n + 1);
        vector<int> back(n);
        double best = 0;
        int pivot = 0;
        for (int id : crossing) {
            int begin = 0, limit = n;
            double initial = 0;
            if (id >= 0) {
                auto &u = edits[id];
                begin = u.start + u.span - n;
                limit = u.start;
                initial = u.saving;
            }
            gain[limit] = initial;
            for (int i = limit - 1; i >= begin; i--) {
                gain[i] = gain[i + 1];
                back[i] = -1;
                for (int j : byStart[i]) {
                    const auto &e = edits[j];
                    if (i + e.span > limit) continue;
                    double value = e.saving + gain[i + e.span];
                    if (value > gain[i]) {
                        gain[i] = value;
                        back[i] = j;
                    }
                }
            }
            if (gain[begin] <= best) continue;
            best = gain[begin];
            std::fill(starts.begin(), starts.end(), -1);
            pivot = 0;
            if (id >= 0) {
                pivot = limit;
                starts[pivot] = id;
            }
            for (int i = begin; i < limit;) {
                int j = back[i];
                starts[i] = j;
                i += j >= 0 ? edits[j].span : 1;
            }
        }
        apply(base, pivot);
        if (trial.size() < 3 || score(trial) >= old) return base;
        result = trial;
        return result;
    }
};
