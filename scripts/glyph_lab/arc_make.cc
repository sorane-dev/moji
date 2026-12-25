// Build one candidate per selected glyph. Fit absolute point positions
// jointly at all source masters, then test geometry between masters.
#include "arc_fit.h"
#include "arc_winding.h"
#include "arc_pack.h"
#include "arc_clearance.h"
#include "arc_rank.h"
#include <filesystem>
#include <sstream>

using namespace compact;
namespace fs = std::filesystem;
namespace {
using clearance::Curve;
using clearance::Fixer;
using clearance::Vec;
struct Entry {
    int gid = 0, count = 0, edits = 0;
    bool keep = false;
    array<int, 5> scores{};
    string record;
};
Outline snap(const Shape &s, int upm) {
    Outline p(s.pts.size());
    size_t c = 0;
    for (size_t j = 0; j < s.pts.size(); j++) {
        auto &v = p[j];
        auto m = s.pts[j].m;
        auto base = (m[0] * (upm / 2048.)).rounded();
        for (int k = 0; k < 4; k++) {
            auto point = (m[k] * (upm / 2048.)).rounded();
            if (k) point = point - base;
            v.data[k] = {int(point.x), int(point.y)};
        }
        v.flags = s.pts[j].tag;
        if (s.ends.at(c) == int(j)) {
            v.flags |= 128;
            ++c;
        }
    }
    check(c == s.ends.size(), "unfinished contour");
    return p;
}
struct Work {
    arcs::Fit fit;
    arcs::Rotate rotate;
    arcs::Rank rank;
    Fixer fix;
    int units, step;
    Work(const char *name, int idx, int upm, int peak, int stride, arcs::Options options)
        : rank(name, idx, upm, peak), fix(upm, peak / 16384.), units(upm), step(stride) {
        fit.cfg = options;
    }
    void make(const Shape &source, Entry &out) {
        const int gid = out.gid;
        const auto signs = arcs::direction(source);
        const auto target = fit.convert(source);
        Outline shape = snap(target, units);
        check(target.ends.size() == signs.size(), "removed contour");
        out.count = int(source.pts.size());
        rank.load(gid);
        out.keep = rank.keep_medium(shape);
        const auto raw = shape;
        for (int attempt = 0; attempt < 2; attempt++) {
            shape = raw;
            if (attempt) out.keep = !out.keep;
            fix.prepare(shape, out.keep);
            fix.sign = signs;
            out.edits = fix.fix(step, std::max(3, units / 450), 5);
            fix.write(shape);
            if (out.edits >= 0) break;
            if (attempt || out.edits == -300 || out.edits == -400 || out.edits == -700) break;
        }
        rotate.apply(shape, false);
        for (int k = 0; k < 5; k++)
            out.scores[k] = rank.score(shape, k, out.keep);
        out.record = record(shape);
    }
};
} // namespace
int main(int argc, char **argv) {
    if (argc != 13 && argc != 14) {
        std::cerr << "usage: arc_make FONT INDEX OUT UPM KNEE STRIDE_OR_MASK WEIGHT_STEP REST MOVING "
                     "CONTROLS AREA_COST REFINEMENTS [PROFILE]\n";
        return 2;
    }
    int idx = std::stoi(argv[2]), units = std::stoi(argv[4]), peak = std::stoi(argv[5]);
    int step = std::stoi(argv[7]);
    arcs::Options op{std::stod(argv[8]),  std::stod(argv[9]), std::stoi(argv[10]), std::stod(argv[11]), .25,
                     std::stoi(argv[12]), units / 2048.};
    if (argc == 14) op.profile = std::stoi(argv[13]);
    check(units >= 1024 && units <= 8192 && step > 0 && 100 % step == 0 && idx >= 0 && idx < 3 && peak > 0 &&
              peak < 16384 && op.rest > 0 && op.motion > 0 && op.controls > 0 && op.controls <= 4,
          "parameters");
    fs::path root = argv[3];
    fs::create_directories(root);
    Library lib;
    Teacher f(lib.lib, argv[1], idx);
    int n = f.offsets.size() - 1;
    vector<Entry> data;
    auto add = [&](int i) {
        data.emplace_back();
        data.back().gid = i;
    };
    if (fs::is_regular_file(argv[6])) {
        std::ifstream mask(argv[6], std::ios::binary);
        for (int i = 0; i < n; i++) {
            int mark = mask.get();
            check(mark == 0 || mark == 1, "bad mask");
            if (mark) add(i);
        }
        check(mask.peek() == EOF, "extra IDs");
    } else {
        int stride = std::stoi(argv[6]);
        check(stride > 0, "stride");
        for (int i = 0; i < n; i += stride)
            add(i);
    }
    check(!data.empty(), "no glyphs");
    int fixed = 0, failed = 0, keep = 0, done = 0;
    double start = omp_get_wtime();
#pragma omp parallel reduction(+ : fixed, failed, keep)
    {
        Work work(argv[1], idx, units, peak, step, op);
#pragma omp for schedule(dynamic, 3)
        for (size_t j = 0; j < data.size(); j++) {
            Entry &e = data[j];
            work.make(f.get(e.gid, 2048), e);
            fixed += e.edits > 0;
            failed += e.edits < 0;
            keep += e.keep;
            int count;
#pragma omp atomic capture
            count = ++done;
            if (count % 10000 == 0)
                std::cout << count << " at " << omp_get_wtime() - start << " s" << std::endl;
        }
    }
    vector<string> records;
    std::ofstream log, mask;
    log.exceptions(std::ios::badbit | std::ios::failbit);
    mask.exceptions(std::ios::badbit | std::ios::failbit);
    log.open(root / "fit.tsv");
    mask.open(root / "mid.keep", std::ios::binary);
    log << "gid\told\tedits\tmid\ti300\ti400\ti500\ti600\ti700\n";
    for (auto &e : data) {
        log << e.gid << "\t" << e.count << "\t" << e.edits << "\t" << e.keep;
        for (int x : e.scores)
            log << "\t" << x;
        log << "\n";
        records.push_back(std::move(e.record));
        mask.put(char(e.keep));
    }
    save(root / "source.bgv", units, records);
    std::cout << data.size() << " glyphs, " << fixed << " repaired, " << failed << " unresolved, " << keep
              << " midpoints, " << omp_get_wtime() - start << " s" << std::endl;
}
