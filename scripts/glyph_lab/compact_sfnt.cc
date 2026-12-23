// Encode integer quadratic coordinates and OpenType variation tuples.
// Keeping the default contours and the deltas separate also lets the
// builder retain original instructions only for the matching point order.
#include "compact_stream.h"
#include <filesystem>
#include <iostream>
#include <limits>
#include <numeric>
#include <omp.h>

namespace fs = std::filesystem;
namespace {
using namespace compact;
using std::string;
constexpr int defaultPeak = 5461; // round((500-400)/(700-400) * 16384)
void be16(string &dst, int n) {
    check(n >= -32768 && n <= 65535, "sfnt word overflow");
    dst += char(n >> 8);
    dst += char(n);
}
void be32(string &dst, uint32_t n) {
    be16(dst, n >> 16);
    be16(dst, n & 65535);
}

struct Glyph {
    string glyf, gvar;
    int xmin = 0, ymin = 0, xmax = 0, ymax = 0, contours = 0;
};

void encode_glyph(const Outline &shape, Glyph &out) {
    if (shape.empty()) return;
    V prev{};
    out.xmin = out.xmax = shape.front().data[0].x;
    out.ymin = out.ymax = shape.front().data[0].y;
    string ends, flags, xs, ys;
    int last = -1, count = 0;
    auto flush = [&](int flag) {
        if (count > 0) {
            flags += char(last | (count > 1 ? 8 : 0));
            if (count > 1) flags += char(count - 1);
        }
        count = 0;
        last = flag;
    };
    auto add = [](string &dst, int delta, int shift) {
        if (!delta) return 16 << shift;
        if (std::abs(delta) <= 255) {
            dst += char(std::abs(delta));
            return (delta < 0 ? 2 : 18) << shift;
        }
        check(delta >= -32768 && delta <= 32767, "glyf delta overflow");
        be16(dst, delta);
        return 0;
    };
    for (size_t i = 0; i < shape.size(); ++i) {
        V p = shape[i].data[0];
        out.xmin = std::min(out.xmin, p.x);
        out.xmax = std::max(out.xmax, p.x);
        out.ymin = std::min(out.ymin, p.y);
        out.ymax = std::max(out.ymax, p.y);
        int flag = (shape[i].flags & 1) | add(xs, p.x - prev.x, 0) | add(ys, p.y - prev.y, 1);
        if (flag != last || count == 256) flush(flag);
        ++count;
        if (shape[i].flags & 128) {
            ++out.contours;
            be16(ends, int(i));
        }
        prev = p;
    }
    flush(-1);
    check(shape.back().flags & 128, "open glyf contour");
    string &dst = out.glyf;
    for (int a : {out.contours, out.xmin, out.ymin, out.xmax, out.ymax})
        be16(dst, a);
    dst += ends;
    be16(dst, 0); // no glyph instructions
    dst += flags;
    dst += xs;
    dst += ys;
    if (dst.size() & 1) dst += char(0);
}

// TrueType packed delta runs. Find the exact shortest encoding, allowing
// isolated zeros in byte runs or short values in word runs.
void pack(string &dst, const vector<int> &values) {
    const int n = int(values.size());
    struct Step {
        int cost = 0, len = 0, type = 0;
    };
    vector<Step> best(n + 1);
    for (int i = n - 1; i >= 0; --i) {
        int type = 0;
        best[i].cost = std::numeric_limits<int>::max();
        for (int j = i; j < n && j < i + 64; ++j) {
            int v = values[j];
            if (v < -128 || v > 127)
                type = 2;
            else if (v && !type)
                type = 1;
            int cost = 1 + (j - i + 1) * type + best[j + 1].cost;
            if (cost <= best[i].cost) best[i] = {cost, j - i + 1, type};
        }
    }
    for (int i = 0; i < n;) {
        auto step = best[i];
        dst += char((step.type == 0 ? 128 : step.type == 1 ? 0 : 64) | (step.len - 1));
        int stop = i + step.len;
        for (; i < stop; ++i) {
            if (step.type == 1) dst += char(values[i]);
            if (step.type == 2) be16(dst, values[i]);
        }
    }
}
// One set of explicit points is shared by all tuples. Reconstruct the
// others using the OpenType IUP rule in the default (unscaled) grid.
// The shortest path around a contour keeps a high-curvature pivot and
// skips spans only when every omitted delta satisfies the error bound.
double predict(int x, int a, int b, int u, int v) {
    if (a == b) return u == v ? u : 0;
    if (a > b) {
        std::swap(a, b);
        std::swap(u, v);
    }
    if (x <= a) return u;
    if (x >= b) return v;
    return u + double(v - u) * (x - a) / (b - a);
}
vector<int> anchors(const Outline &p, bool middle, double tol) {
    vector<int> ids;
    const double limit = tol * tol + 1e-12;
    int start = 0;
    vector<int> count, back;
    for (int last = 0; last < int(p.size()); last++) {
        if (!(p[last].flags & 128)) continue;
        int n = last + 1 - start, pivot = start;
        int64_t worst = -1;
        bool varies = false;
        for (int i = start; i <= last; i++) {
            int64_t change = 0;
            for (int m = 1; m <= 3; m++)
                if (m != 2 || middle) {
                    auto a = p[i == start ? last : i - 1].data[m];
                    auto b = p[i].data[m];
                    auto c = p[i == last ? start : i + 1].data[m];
                    int64_t x = a.x + c.x - 2 * b.x, y = a.y + c.y - 2 * b.y;
                    change += x * x + y * y;
                    varies |= b.x || b.y;
                }
            if (change > worst) {
                worst = change;
                pivot = i;
            }
        }
        if (!varies) {
            start = last + 1;
            continue;
        }
        if (!worst) {
            ids.push_back(start);
            start = last + 1;
            continue;
        }
        auto at = [&](int k) { return k + pivot > last ? k + pivot - n : k + pivot; };
        auto valid = [&](int i, int j) {
            const auto &l = p[at(i)].data;
            const auto &r = p[at(j)].data;
            for (int k = i + 1; k < j; k++) {
                const auto &q = p[at(k)].data;
                for (int m = 1; m <= 3; m++)
                    if (m != 2 || middle) {
                        double dx = predict(q[0].x, l[0].x, r[0].x, l[m].x, r[m].x) - q[m].x;
                        if (dx * dx > limit) return false;
                        double dy = predict(q[0].y, l[0].y, r[0].y, l[m].y, r[m].y) - q[m].y;
                        if (dx * dx + dy * dy > limit) return false;
                    }
            }
            return true;
        };
        count.assign(n + 1, n + 1);
        back.resize(n + 1);
        count[0] = 0;
        for (int j = 1; j <= n; j++) {
            for (int i = std::max(j - 20, 0); i < j; i++) {
                if (count[i] + 1 < count[j] && valid(i, j)) {
                    count[j] = count[i] + 1;
                    back[j] = i;
                }
            }
        }
        for (int k = n; k > 0; k = back[k])
            ids.push_back(at(k));
        start = last + 1;
    }
    std::sort(ids.begin(), ids.end());
    return ids;
}

string point_list(const vector<int> &ids) {
    string out;
    int n = int(ids.size());
    check(n > 0 && n < 32768, "bad explicit point count");
    if (n < 128)
        out += char(n);
    else
        be16(out, 0x8000 | n);
    int prev = 0;
    for (int i = 0; i < n;) {
        int begin = i;
        bool wide = ids[i] - prev > 255;
        size_t head = out.size();
        out += char(0);
        while (i < n && i - begin < 128 && ((ids[i] - prev > 255) == wide)) {
            int value = ids[i] - prev;
            if (wide)
                be16(out, value);
            else
                out += char(value);
            prev = ids[i++];
        }
        out[head] = char((wide ? 128 : 0) | (i - begin - 1));
    }
    return out;
}

string tuple_data(const Outline &shape, int peak, bool middle, const vector<int> &ids) {
    if (shape.empty()) return {};
    string header, data = ids.empty() ? string(1, '\0') : point_list(ids);
    int count = 0;
    vector<int> values(ids.empty() ? shape.size() + 4 : ids.size()); // stationary phantoms
    for (int m = 1; m <= 3; m++) {
        if (!middle && m == 2) continue;
        bool varies = false;
        for (const auto &v : shape)
            varies |= v.data[m].x != 0 || v.data[m].y != 0;
        if (!varies) continue;
        ++count;
        size_t start = data.size();
        for (bool y : {false, true}) {
            if (ids.empty()) {
                for (size_t i = 0; i < shape.size(); i++)
                    values[i] = y ? shape[i].data[m].y : shape[i].data[m].x;
            } else {
                for (size_t i = 0; i < ids.size(); i++)
                    values[i] = y ? shape[ids[i]].data[m].y : shape[ids[i]].data[m].x;
            }
            pack(data, values);
        }
        be16(header, int(data.size() - start));
        be16(header, (m - 1) | (m == 1 || !middle ? 0 : 0x4000));
        if (m != 1 && middle) {
            be16(header, m == 2 ? 0 : peak);
            be16(header, 16384);
        }
    }
    if (!count) return {};
    string prefix;
    be16(prefix, 0x8000 | count);
    be16(prefix, 4 + int(header.size()));
    return prefix + header + data;
}

string variations(const Outline &shape, int peak, bool middle, double tol) {
    string complete = tuple_data(shape, peak, middle, {});
    if (tol < 0 || complete.empty()) return complete;
    auto ids = anchors(shape, middle, tol);
    if (ids.empty() || ids.size() >= shape.size()) return complete;
    string shorter = tuple_data(shape, peak, middle, ids);
    return shorter.size() < complete.size() ? shorter : complete;
}

void write(const fs::path &path, const string &s) {
    std::ofstream out;
    out.exceptions(std::ios::failbit | std::ios::badbit);
    out.open(path, std::ios::binary);
    out << s;
    out.close();
}
} // namespace

int main(int argc, char **argv) {
    if (argc < 3 || argc > 6) {
        std::cerr << "usage: compact_sfnt FILE.bgv OUTDIR [PEAK [IUP_TOL [ALL|LINEAR|MASK]]]\n";
        return 2;
    }
    int peak = argc >= 4 ? std::stoi(argv[3]) : defaultPeak;
    double tol = argc >= 5 ? std::stod(argv[4]) : -1;
    string mode = argc >= 6 ? argv[5] : "ALL";
    check(peak > 0 && peak < 16384, "invalid peak");
    Reader in(argv[1]);
    const int units = in.size(), n = in.size();
    check(units >= 16 && units <= 16384 && n > 0 && n <= 65535, "invalid font header");
    fs::path root = argv[2];
    fs::create_directories(root);
    vector<uint8_t> keep(n, mode == "ALL");
    if (mode != "ALL" && mode != "LINEAR") {
        std::ifstream mask(mode, std::ios::binary);
        mask.read(reinterpret_cast<char *>(keep.data()), n);
        check(mask.good() && mask.peek() == EOF, "bad interpolation mask");
    }
    vector<Glyph> glyphs(n);
    vector<Outline> base(n);
    read_outlines(in, base);
    double start = omp_get_wtime();
#pragma omp parallel for schedule(dynamic, 64)
    for (int i = 0; i < n; i++) {
        encode_glyph(base[i], glyphs[i]);
        glyphs[i].gvar = variations(base[i], peak, keep[i] != 0, tol);
    }
    string glyf, loca, offsets, data;
    std::ofstream tsv;
    tsv.exceptions(std::ios::failbit | std::ios::badbit);
    tsv.open(root / "boxes.tsv");
    tsv << units << "\t" << n << "\t" << peak << "\n";
    int i = 0;
    for (const auto &g : glyphs) {
        be32(loca, glyf.size());
        be32(offsets, data.size());
        glyf += g.glyf;
        data += g.gvar;
        tsv << g.xmin << "\t" << g.ymin << "\t" << g.xmax << "\t" << g.ymax << "\t" << g.contours << "\t"
            << base[i++].size() << "\n";
    }
    be32(loca, glyf.size());
    be32(offsets, data.size());
    string gvar;
    be16(gvar, 1);
    be16(gvar, 0);
    be16(gvar, 1);
    be16(gvar, 3);
    be32(gvar, 20 + offsets.size());
    be16(gvar, n);
    be16(gvar, 1);
    be32(gvar, 26 + offsets.size());
    gvar += offsets;
    for (int v : {-16384, peak, 16384})
        be16(gvar, v);
    gvar += data;
    write(root / "glyf", glyf);
    write(root / "loca", loca);
    write(root / "gvar", gvar);
    std::cout << n << " glyphs, glyf " << glyf.size() << " gvar " << gvar.size() << " "
              << omp_get_wtime() - start << " s\n";
}
