#include "arc_rank.h"
#include <filesystem>
#include <sstream>
using namespace compact;
using namespace fit;
namespace fs = std::filesystem;
int main(int argc, char **argv) {
    if (argc < 7) return 2;
    fs::path root = argv[1];
    Reader input((root / "source.bgv").c_str());
    const int units = input.size(), n = input.size(), idx = std::stoi(argv[3]);
    const double knee = std::stod(argv[4]) / 16384.;
    vector<Outline> shapes(n);
    read_outlines(input, shapes);
    vector<int> gids(n);
    std::ifstream id(root / "fit.tsv");
    string line;
    std::getline(id, line);
    for (auto &i : gids) {
        std::getline(id, line);
        i = std::stoi(line);
    }
    check(id.good(), "bad ids");
    std::ifstream mask(root / "mid.keep", std::ios::binary);
    vector<uint8_t> keep(n);
    mask.read(reinterpret_cast<char *>(keep.data()), n);
    check(mask.good(), "missing mask");
    vector<int> ws;
    for (int i = 6; i < argc; i++)
        ws.push_back(std::stoi(argv[i]));
    int px = std::stoi(argv[5]);
    vector<vector<int>> result(n, vector<int>(2 * ws.size(), 0));
#pragma omp parallel
    {
        Library lib;
        Face old(lib.lib, argv[2], idx);
        auto f = old.face;
        arcs::Draw draw;
        Mask m, r;
#pragma omp for schedule(dynamic)
        for (int a = 0; a < int(ws.size()); a++) {
            int w = ws[a];
            FT_Fixed weight = w * 65536;
            ftcheck(FT_Set_Var_Design_Coordinates(f, 1, &weight));
            ftcheck(fit_size(f, px));
            for (int j = 0; j < n; j++) {
                const auto &shape = shapes[j];
                if (shape.empty()) continue;
                draw.render(lib.lib, shape, units, px, w, knee, keep[j], m);
                ftcheck(FT_Load_Glyph(f, gids[j], FT_LOAD_NO_HINTING | FT_LOAD_NO_BITMAP | FT_LOAD_RENDER));
                auto g = f->glyph;
                auto &b = g->bitmap;
                r.x = g->bitmap_left;
                r.y = top_of_em(px) - g->bitmap_top;
                r.w = b.width;
                r.h = b.rows;
                r.pixels.clear();
                if (r.w && r.h) r.pixels.assign(b.buffer, b.buffer + r.w * r.h);
                r.ink = std::accumulate(r.pixels.begin(), r.pixels.end(), 0u);
                if (r.ink && m.ink) {
                    result[j][a * 2] = overlap(m, r);
                    if (px <= 128) result[j][2 * a + 1] = int(count_white(m)) - count_white(r);
                }
            }
        }
    }
    std::ofstream out(root / ("cmp-" + std::to_string(px) + ".tsv"));
    for (int j = 0; j < n; j++) {
        out << gids[j];
        for (auto x : result[j])
            out << " " << x;
        out << "\n";
    }
    std::cout << root << " " << px << " done" << std::endl;
}
