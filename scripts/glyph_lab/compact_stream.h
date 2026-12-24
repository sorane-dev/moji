// Compact editable master records before OpenType serialization.
#pragma once
#include "compact_geometry.h"
namespace compact {
using std::string;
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
} // namespace compact
