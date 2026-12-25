// Compact editable master records before OpenType serialization.
#pragma once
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
using std::string;
using std::vector;
constexpr int weights[] = {400, 300, 500, 700};

inline void check(bool ok, const char *message) {
    if (!ok) throw std::runtime_error(message);
}
struct Reader {
    std::ifstream f;
    explicit Reader(const char *path) {
        f.exceptions(std::ios::badbit | std::ios::failbit);
        f.open(path, std::ios::binary);
        char magic[4];
        f.read(magic, 4);
        check(string(magic, 4) == "BGV1", "not a compact master file");
    }
    int get() { return f.get(); }
    int word() {
        int lo = get();
        return lo + (get() << 8);
    }
    int size() {
        int lo = word();
        return lo + word() * 65536;
    }
};
struct V {
    int x = 0, y = 0;
};
struct Vertex {
    array<V, 4> data;
    int flags;
};
using Outline = vector<Vertex>;
inline void read_outlines(Reader &in, vector<Outline> &base) {
    for (auto &shape : base) {
        int points = in.size();
        check(points >= 0 && points <= 32760, "invalid point count");
        shape.resize(points);
        for (auto &p : shape) {
            for (auto &d : p.data) {
                d.x = int16_t(in.word());
                d.y = int16_t(in.word());
            }
            p.flags = in.get();
            check((p.flags & 126) == 0, "invalid point type");
        }
        check(shape.empty() || (shape.back().flags & 128), "open outline");
    }
    check(in.f.peek() == std::char_traits<char>::eof(), "trailing data");
}

inline void u16(std::string &dest, int n) {
    check(n >= -32768 && n <= 65535, "16-bit overflow");
    dest += char(n);
    dest += char(n >> 8);
}
inline void u32(std::string &dest, uint32_t n) {
    u16(dest, n & 65535);
    u16(dest, n >> 16);
}

inline std::string record(const Outline &shape) {
    std::string s;
    s.reserve(4 + 17 * shape.size());
    u32(s, shape.size());
    for (const auto &p : shape) {
        for (auto v : p.data) {
            check(v.x >= -32768 && v.x <= 32767 && v.y >= -32768 && v.y <= 32767, "master overflow");
            u16(s, v.x);
            u16(s, v.y);
        }
        s += char(p.flags);
    }
    return s;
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
