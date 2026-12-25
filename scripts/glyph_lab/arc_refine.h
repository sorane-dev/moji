// Included in namespace arcs. Improve the area match of the compact
// outline, using one sparse linear system per closed contour and master.
struct Anchor {
    int path, vertex;
};
struct Matrix {
    double xx = 0, xy = 0, yy = 0;
    P operator*(P p) const { return {p.x * xx + p.y * xy, p.x * xy + p.y * yy}; }
    Matrix operator*(double s) const { return {xx * s, xy * s, yy * s}; }
    void add(Matrix a) {
        xx += a.xx;
        xy += a.xy;
        yy += a.yy;
    }
    P invert(P v) const {
        double det = xx * yy - xy * xy;
        return det > 1.e-12 ? P{v.x * yy - v.y * xy, v.y * xx - v.x * xy} * (1 / det) : P{};
    }
};
struct Row {
    Matrix self;
    struct Link {
        int j;
        Matrix weight;
    };
    int count = 0;
    array<Link, 12> links;
    P rhs{};
    void add(int j, Matrix mat) {
        for (int k = 0; k < count; k++)
            if (links[k].j == j) {
                links[k].weight.add(mat);
                return;
            }
        check(count < 12, "neighbor overflow");
        links[count++] = {j, mat};
    }
};
struct Refine {
    vector<Row> rows;
    vector<P> value, initial, change;
    void adjust(const vector<Node> &path, const vector<Anchor> &links, Shape &dest, int from, int master,
                int rounds, double quant, int profile) {
        int n = dest.pts.size() - from;
        value.resize(n);
        initial.resize(n);
        rows.resize(n);
        change.resize(n);
        for (int j = 0; j < n; j++)
            initial[j] = value[j] = dest.pts[from + j].m[master];
        for (int iteration = 0; iteration < rounds; iteration++) {
            for (int j = 0; j < n; j++) {
                auto &row = rows[j];
                row.count = 0;
                double lambda = dest.pts[from + j].tag ? 3.2 : .22;
                if (profile & 4) lambda *= .55;
                row.self = {lambda, 0, lambda};
                row.rhs = (initial[j] - value[j]) * lambda;
            }
            for (size_t a = 1; a < links.size(); a++) {
                auto [start, first] = links[a - 1];
                auto [end, last] = links[a];
                int K = last - first - 1;
                if (K < 0 || K > 4 || start == end) continue;
                P z[6];
                int ids[6];
                for (int j = 0; j < K + 2; j++) {
                    ids[j] = (first + j) % n;
                    z[j] = value[ids[j]];
                }
                double L = path[end].s[master] - path[start].s[master];
                if (L < 1.e-6) continue;
                for (int k = start; k <= end; k++) {
                    P p = path[k].p[master], q, tangent{};
                    double basis[6]{};
                    double s = (path[k].s[master] - path[start].s[master]) / L;
                    if (K == 0) {
                        tangent = z[1] - z[0];
                        double norm = tangent.norm2();
                        double t = norm < 1.e-7 ? s : std::clamp((p - z[0]).dot(tangent) / norm, 0., 1.);
                        basis[0] = 1 - t;
                        basis[1] = t;
                        q = z[0] + tangent * t;
                    } else {
                        double t = K * s;
                        for (int pass = 0; pass <= 4; pass++) {
                            Basis e(t, K);
                            int i = e.seg;
                            P u = (i == 0 ? z[i] : (z[i] + z[i + 1]) * .5);
                            P v = z[i + 1], w = i == K - 1 ? z[K + 1] : (v + z[i + 2]) * .5;
                            q = u * (e.v * e.v) + v * (2 * e.v * e.u) + w * (e.u * e.u);
                            tangent = (v - u) * (2 * e.v) + (w - v) * (2 * e.u);
                            const double nn = tangent.norm2();
                            double dt = nn > 1.e-7 ? std::clamp((p - q).dot(tangent) / nn, -.28, .28) : 0.;
                            double target = std::clamp(t + dt, 0., double(K));
                            if (pass == 4 || std::abs(target - t) < 1.e-5) {
                                basis[i] = e.v * e.v * (i == 0 ? 1 : .5);
                                basis[i + 2] = e.u * e.u * (i == K - 1 ? 1 : .5);
                                basis[i + 1] = 1. - basis[i] - basis[i + 2];
                                break;
                            }
                            t = target;
                        }
                    }
                    double arc =
                        (path[std::min(end, k + 1)].s[master] - path[std::max(start, k - 1)].s[master]) * .5;
                    P r = p - q, dir = tangent.unit();
                    double err = std::abs(r.dot(dir.normal()));
                    // IRLS approximates the change in area more closely than
                    // minimizing unweighted distances at the CFF control knots.
                    double wt = (arc + .6) / std::sqrt(((profile & 4) ? .19 : .72) + err * err);
                    Matrix mat{(1 - .991 * dir.x * dir.x) * wt, -.991 * dir.x * dir.y * wt,
                               (1 - .991 * dir.y * dir.y) * wt};
                    for (int j = 0; j < K + 2; j++) {
                        double b = basis[j];
                        if (b < 1.e-9) continue;
                        Row &row = rows[ids[j]];
                        row.rhs += (mat * r) * b;
                        for (int l = 0; l < K + 2; l++)
                            if (basis[l] > 1.e-9) {
                                Matrix m = mat * (b * basis[l]);
                                if (ids[l] == ids[j])
                                    row.self.add(m);
                                else
                                    row.add(ids[l], m);
                            }
                    }
                }
            }
            std::fill(change.begin(), change.end(), P{});
            const bool grid = iteration == rounds - 1 && quant > 0;
            for (int sweep = 0; sweep < (grid ? 9 : 5); sweep++) {
                for (int j = 0; j < n; j++) {
                    auto &row = rows[j];
                    P v = row.rhs;
                    for (int k = 0; k < row.count; k++) {
                        const auto &e = row.links[k];
                        v = v - e.weight * change[e.j];
                    }
                    P d = row.self.invert(v);
                    double limit = dest.pts[from + j].tag ? 2.25 : 5.0;
                    P step = d + value[j] - initial[j];
                    if (step.norm2() > limit * limit) d = initial[j] + step.unit() * limit - value[j];
                    if (grid && sweep >= 4) {
                        P mid = ((value[j] + d) * quant).rounded() * (1 / quant) - value[j];
                        P best = mid;
                        double loss = 1.e100;
                        for (int x = -1; x <= 1; x++)
                            for (int y = -1; y <= 1; y++) {
                                P c = mid + P{x / quant, y / quant};
                                double cost = c.dot(row.self * c - v * 2);
                                if (master == 0 && (profile & 2)) {
                                    // Small preference for exactly aligned lines or
                                    // byte-sized deltas at comparable fitting cost.
                                    for (int l : {(j + n - 1) % n, (j + 1) % n}) {
                                        auto d = ((value[j] + c) - (value[l] + change[l])) * quant;
                                        auto price = [](double t) {
                                            double a = std::abs(t);
                                            return (a >= .5) + (a >= 255.5);
                                        };
                                        cost += ((profile & 8) ? 9. : 2.5) * (price(d.x) + price(d.y));
                                    }
                                }
                                if (cost < loss) {
                                    loss = cost;
                                    best = c;
                                }
                            }
                        d = best;
                    }
                    change[j] = d;
                }
            }
            for (int j = 0; j < n; j++)
                value[j] += change[j];
        }
        for (int j = 0; j < n; j++)
            dest.pts[from + j].m[master] = value[j];
    }
};
