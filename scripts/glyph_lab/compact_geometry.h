// Shared geometry of the compact variable font studies. Coordinates are in
// design units, Y up. Index zero is Regular, then Light, Medium and Bold.
#pragma once
#include <ft2build.h>
#include FT_FREETYPE_H
#include FT_MULTIPLE_MASTERS_H
#include FT_TRUETYPE_TABLES_H
#include <algorithm>
#include <array>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <fstream>
#include <stdexcept>
#include <string>
#include <vector>

namespace compact {
using std::array;
using std::vector;
constexpr int weights[] = {400, 300, 500, 700};

inline void check(bool ok, const char *message) {
    if (!ok) throw std::runtime_error(message);
}
inline void ftcheck(FT_Error e) {
    if (e) throw std::runtime_error("FreeType error " + std::to_string(e));
}

struct P {
    double x = 0, y = 0;
    P operator+(P q) const { return {x + q.x, y + q.y}; }
    P operator-(P q) const { return {x - q.x, y - q.y}; }
    P operator*(double t) const { return {x * t, y * t}; }
    P &operator+=(P q) {
        x += q.x;
        y += q.y;
        return *this;
    }
    double dot(P q) const { return x * q.x + y * q.y; }
    double norm2() const { return dot(*this); }
    double len() const { return std::sqrt(norm2()); }
    P unit() const {
        const double l = len();
        return l > 1.e-8 ? (*this) * (1 / l) : P{};
    }
    P normal() const { return {-y, x}; }
    P rounded() const { return {std::round(x), std::round(y)}; }
};
inline P lerp(P a, P b, double t) {
    return a + (b - a) * t;
}
using Masters = array<P, 4>;
inline Masters mix(const Masters &a, const Masters &b, double t) {
    Masters v;
    for (int i = 0; i < 4; ++i)
        v[i] = lerp(a[i], b[i], t);
    return v;
}
struct Point {
    Masters m;
    int tag;
};
struct Shape {
    vector<Point> pts;
    vector<int> ends;
    void add(const Masters &p, int tag) { pts.push_back(Point{p, tag}); }
    void close() { ends.push_back(int(pts.size()) - 1); }
};

struct Library {
    FT_Library lib{};
    Library() { ftcheck(FT_Init_FreeType(&lib)); }
    ~Library() { FT_Done_FreeType(lib); }
};
struct Face {
    FT_Face face{};
    Face(FT_Library lib, const char *file, int index, int weight = 0) {
        ftcheck(FT_New_Face(lib, file, index, &face));
        if (weight) {
            FT_Fixed w = weight * 65536;
            ftcheck(FT_Set_Var_Design_Coordinates(face, 1, &w));
        }
    }
    const FT_Outline &outline(int gid) const {
        ftcheck(FT_Load_Glyph(face, gid, FT_LOAD_NO_SCALE | FT_LOAD_NO_HINTING | FT_LOAD_NO_BITMAP));
        return face->glyph->outline;
    }
};
// Decode the exact subset of CFF2 emitted by pan_codec.program in
// v0.10.0. FreeType may drop a closing point at just one master if that
// point coincides with the start, so do not zip its rendered outlines.
struct Teacher {
    vector<uint8_t> bytes;
    vector<size_t> offsets;
    explicit Teacher(FT_Library lib, const char *path, int index) {
        Face font(lib, path, index);
        FT_ULong size = 0;
        auto tag = FT_MAKE_TAG('C', 'F', 'F', '2');
        ftcheck(FT_Load_Sfnt_Table(font.face, tag, 0, nullptr, &size));
        bytes.resize(size);
        ftcheck(FT_Load_Sfnt_Table(font.face, tag, 0, bytes.data(), &size));
        // Source hashes are pinned by the build script. Check the specific
        // top DICT entry (88 CharStrings) and the three-region design.
        check(font.face->units_per_EM == 16384 && bytes.size() > 96 && bytes[0] == 2 && bytes[2] == 5 &&
                  bytes[4] == 31 && bytes[32] == 227 && bytes[33] == 17 && bytes[34] == 179 &&
                  bytes[35] == 24 && bytes[92] == 4,
              "unexpected v0.10 CFF2 layout");
        auto get = [&](size_t at) -> uint32_t {
            check(at + 4 <= bytes.size(), "truncated INDEX");
            return uint32_t(bytes[at]) << 24 | bytes[at + 1] << 16 | bytes[at + 2] << 8 | bytes[at + 3];
        };
        uint32_t n = get(88);
        check(n == font.face->num_glyphs, "CFF2 count");
        size_t base = 93 + 4 * (n + 1) - 1;
        for (uint32_t k = 0; k <= n; k++) {
            size_t p = base + get(93 + 4 * k);
            check(p <= bytes.size() && (k ? p >= offsets.back() : p == base + 1), "bad offsets");
            offsets.push_back(p);
        }
    }
    Shape get(int gid, int units) const {
        size_t pos = offsets.at(gid), end = offsets.at(gid + 1);
        auto read = [&]() {
            check(pos < end, "number past glyph");
            return int(bytes[pos++]);
        };
        const double scale = double(units) / 16384.;
        struct Number {
            int v[4];
        };
        Number stack[513];
        int sp = 0;
        Masters here{};
        Shape out;
        out.pts.reserve((end - pos) / 6);
        while (pos < end) {
            int op = read();
            if (op == 28 || op >= 32) {
                check(sp < 513 && op != 255, "bad operand");
                int n;
                if (op == 28) {
                    int hi = read();
                    n = int16_t((hi << 8) | read());
                } else if (op <= 246)
                    n = op - 139;
                else if (op <= 250)
                    n = 108 + 256 * (op - 247) + read();
                else
                    n = -108 - 256 * (op - 251) - read();
                stack[sp++] = {{n, n, n, n}};
                continue;
            }
            if (op == 16) {
                check(sp >= 5, "short blend");
                int n = stack[--sp].v[0];
                check(n >= 1 && n <= sp / 4, "bad blend count");
                int first = sp - 4 * n;
                for (int j = 0; j < n; ++j)
                    for (int k = 1; k < 4; ++k)
                        stack[first + j].v[k] += stack[first + n + 3 * j + k - 1].v[0];
                sp -= 3 * n;
                continue;
            }
            check(sp > 0 && ((op == 21 && sp == 2) || (op == 5 && sp % 2 == 0) || (op == 8 && sp % 6 == 0)),
                  "unexpected CFF2 operator");
            if (op == 21 && !out.pts.empty()) out.close();
            for (int j = 0; j < sp; j += 2) {
                for (int k = 0; k < 4; k++)
                    here[k] += P{scale * stack[j].v[k], scale * stack[j + 1].v[k]};
                out.add(here, op == 8 && j % 6 != 4 ? 2 : 1);
            }
            sp = 0;
        }
        check(!sp, "residual operands");
        if (!out.pts.empty()) out.close();
        return out;
    }
};

// The last segment may be an implicit closing line, or a closing cubic
// whose final on-curve point was omitted by the FreeType outline API.
template <class Callback> void cubics(const Shape &source, Callback callback) {
    int start = 0;
    for (int end : source.ends) {
        const auto at = [&](int i) -> const Point & { return source.pts[i > end ? start : i]; };
        check(at(start).tag == 1, "CFF contour origin");
        for (int i = start; i <= end;) {
            if (at(i + 1).tag == 1) {
                callback(i == start, true, at(i).m, at(i).m, at(i + 1).m, at(i + 1).m, i == end);
                ++i;
            } else {
                check(i + 2 <= end && at(i + 1).tag == 2 && at(i + 2).tag == 2 && at(i + 3).tag == 1,
                      "malformed CFF cubic");
                callback(i == start, false, at(i).m, at(i + 1).m, at(i + 2).m, at(i + 3).m, i + 2 == end);
                i += 3;
            }
        }
        start = end + 1;
    }
}

// Editable point stream. Little endian BGV1, uint32 units, glyph count,
// uint32 points per glyph, then 8 int16 coordinates and 1 tag byte per
// point. The first pair is absolute, the other three are relative to 400.
// Bit 0 marks a quadratic on-curve point, bit 7 ends a contour.
inline void u16(std::string &dest, int n) {
    check(n >= -32768 && n <= 65535, "16-bit overflow");
    dest += char(n);
    dest += char(n >> 8);
}
inline void u32(std::string &dest, uint32_t n) {
    u16(dest, n & 65535);
    u16(dest, n >> 16);
}
inline std::string encode(const Shape &s, double scale) {
    std::string data;
    data.reserve(4 + 17 * s.pts.size());
    u32(data, s.pts.size());
    size_t c = 0;
    for (size_t i = 0; i < s.pts.size(); i++) {
        const auto &v = s.pts[i];
        check((v.tag == 0 || v.tag == 1) && c < s.ends.size(), "expected quadratic point");
        P base = (v.m[0] * scale).rounded();
        for (int m = 0; m < 4; m++) {
            P q = (v.m[m] * scale).rounded();
            if (m) q = q - base;
            check(q.x >= -32768 && q.x <= 32767 && q.y >= -32768 && q.y <= 32767, "coordinate overflow");
            u16(data, int(q.x));
            u16(data, int(q.y));
        }
        if (s.ends[c] == int(i)) {
            data += char(v.tag | 128);
            ++c;
        } else
            data += char(v.tag);
    }
    check(c == s.ends.size(), "unfinished contour");
    return data;
}
inline void save(const std::string &path, int units, const vector<std::string> &records) {
    std::ofstream out;
    out.exceptions(std::ios::failbit | std::ios::badbit);
    out.open(path, std::ios::binary);
    std::string head = "BGV1";
    u32(head, units);
    u32(head, records.size());
    out << head;
    for (const auto &rec : records) {
        check(!rec.empty(), "missing glyph");
        out << rec;
    }
    out.close();
}
} // namespace compact
