// Encode integer quadratic coordinates and OpenType variation tuples.
// Keeping the default contours and the deltas separate also lets the
// builder retain original instructions only for the matching point order.
#include "compact_codec.h"
#include <filesystem>
#include <iostream>
#include <omp.h>

namespace fs = std::filesystem;
namespace {
using namespace compact;
using std::string;
using namespace compact_codec;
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
        for (auto value : keep)
            check(value < 2, "bad midpoint flag");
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
