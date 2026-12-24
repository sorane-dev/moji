#pragma once
#include "arc_polish.h"
#include "arc_pack.h"
#include "arc_winding.h"
#include "arc_separate.h"
#include <filesystem>
#include <sstream>

using namespace compact;
namespace fs = std::filesystem;
namespace arc_work {
struct Row {
    int gid = 0, old = 0, edits = 0;
    bool keep = false;
    std::array<int, 5> quality{}, holes{};
    string record;
};
struct Worker {
    arcs::Rank rank;
    arcs::Polish adjust;
    arcs::Rotate rotate;
    swept::Separate protect;
    clearance::Fixer fix;
    int units, rounds, step;
    Worker(const char *font, int index, int upm, int peak, int profile, int iterations, int sweep)
        : rank(font, index, upm, peak), adjust(rank, profile), fix(upm, peak / 16384.), units(upm),
          rounds(iterations), step(sweep) {}
    void run(Row &row, const Shape &source, const Outline &input, bool loaded = false) {
        if (!loaded) rank.load(row.gid);
        row.old = source.pts.size();
        Outline p = input;
        if (!p.empty()) {
            if (rounds > 0) {
                adjust.glyph = row.gid;
                adjust.prepare(p);
                for (int master : {0, 1, 3, 2})
                    if (master != 2 || row.keep) adjust.adjust(p, input, master, rounds, row.keep);
            }
            fix.prepare(p, row.keep);
            fix.sign = arcs::direction(source);
            check(fix.sign.size() == fix.measured.signs.size(), "missing loop");
            row.edits = fix.fix(step, std::max(3, units / 512), 4);
            fix.write(p);
            int updates = protect.fix(p, row.keep, fix, 3, 5);
            if (updates < 0)
                row.edits = -1000 + updates;
            else if (updates || row.edits < 0) {
                fix.prepare(p, row.keep);
                fix.sign = arcs::direction(source);
                row.edits = updates;
                for (int w = 300; w <= 700; w += 20) {
                    fix.inspect(w, fix.measured, true);
                    if (fix.penalty(fix.measured)) {
                        row.edits = -2000 - w;
                        break;
                    }
                }
            }
            rotate.apply(p, false);
        }
        for (int k = 0; k < 5; k++) {
            row.quality[k] = rank.score(p, k, row.keep);
            if (!p.empty() && rank.current.ink)
                row.holes[k] = int(fit::count_white(rank.current)) - fit::count_white(rank.reference[k]);
        }
        row.record = record(p);
    }
};
inline void save_results(const fs::path &out, vector<Row> &rows, int units) {
    vector<string> records;
    std::ofstream log, deltas;
    log.exceptions(std::ios::badbit | std::ios::failbit);
    deltas.exceptions(std::ios::badbit | std::ios::failbit);
    log.open(out / "fit.tsv");
    deltas.open(out / "counters.tsv");
    log << "gid\told\tedits\tmid\ti300\ti400\ti500\ti600\ti700\n";
    deltas << "gid\td300\td400\td500\td600\td700\n";
    for (auto &e : rows) {
        log << e.gid << "\t" << e.old << "\t" << e.edits << "\t" << e.keep;
        for (int x : e.quality)
            log << "\t" << x;
        log << "\n";
        deltas << e.gid;
        for (int x : e.holes)
            deltas << "\t" << x;
        deltas << "\n";
        records.push_back(std::move(e.record));
    }
    save(out / "source.bgv", units, records);
    std::ofstream mask;
    mask.exceptions(std::ios::badbit | std::ios::failbit);
    mask.open(out / "mid.keep", std::ios::binary);
    for (const auto &e : rows)
        mask.put(e.keep ? 1 : 0);
}
} // namespace arc_work
