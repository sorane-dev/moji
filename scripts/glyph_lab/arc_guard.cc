// Absorb the effect of a fractional FUnit rounding step in gvar
// decoding. Recheck every candidate after the final cyclic rotation.
#include "arc_separate.h"
#include <iostream>
#include <omp.h>
using namespace compact;

int main(int argc, char **argv) {
    if (argc != 7) {
        std::cerr << "usage: arc_guard SOURCE.bgv MID.keep PEAK MARGIN OUTPUT.bgv LOG.tsv\n";
        return 2;
    }
    Reader r(argv[1]);
    int units = r.size(), n = r.size(), peak = std::stoi(argv[3]);
    double radius = std::stod(argv[4]);
    check(units >= 1024 && units <= 8192 && n > 0 && n <= 65535 && peak > 0 && peak < 16384 && radius > 0 &&
              radius < 1,
          "invalid dimensions");
    vector<Outline> input(n);
    read_outlines(r, input);
    std::ifstream mask(argv[2], std::ios::binary);
    vector<uint8_t> flags(n);
    mask.read(reinterpret_cast<char *>(flags.data()), n);
    check(mask.good() && mask.peek() == EOF, "missing midpoints");
    vector<string> records(n);
    vector<array<int, 5>> log(n);
    double start = omp_get_wtime();
    int fixed = 0, failed = 0;
#pragma omp parallel reduction(+ : fixed, failed)
    {
        clearance::Fixer local(units, peak / 16384.);
        swept::Separate guard;
        guard.study.margin = radius;
#pragma omp for schedule(dynamic, 16)
        for (int i = 0; i < n; i++) {
            auto &p = input[i];
            check(flags[i] < 2, "invalid flag");
            auto result = guard.study.run(p, flags[i]);
            if (result.type) {
                local.prepare(p, flags[i]);
                const auto before = p;
                auto signs = local.sign;
                int status = guard.fix(p, flags[i], local, 3, 6);
                int moves = 0, worst = 0;
                if (status >= 0) {
                    local.prepare(p, flags[i]);
                    if (local.sign != signs) status = -6;
                    for (size_t j = 0; j < p.size(); j++) {
                        int dx = p[j].data[0].x - before[j].data[0].x;
                        int dy = p[j].data[0].y - before[j].data[0].y;
                        for (int k = 0; k < 4; k++) {
                            if (k == 2 && !flags[i]) continue;
                            int x = dx + (k ? p[j].data[k].x - before[j].data[k].x : 0);
                            int y = dy + (k ? p[j].data[k].y - before[j].data[k].y : 0);
                            worst = std::max(worst, std::max(std::abs(x), std::abs(y)));
                            moves += x != 0 || y != 0;
                        }
                    }
                    if (worst > 3) status = -7;
                }
                if (status < 0) {
                    failed++;
                    p = before;
                } else
                    fixed++;
                log[i] = {status, moves, worst, result.type, result.a};
            }
            records[i] = record(p);
        }
    }
    std::ofstream report;
    report.exceptions(std::ios::badbit | std::ios::failbit);
    report.open(argv[6]);
    report << "gid\tchanges\tpositions\tmax\treason\tpoint\n";
    for (int i = 0; i < n; i++) {
        report << i;
        for (auto v : log[i])
            report << '\t' << v;
        report << '\n';
    }
    save(argv[5], units, records);
    std::cout << n << " glyphs, " << fixed << " protected, " << failed << " unresolved "
              << omp_get_wtime() - start << " s\n";
}
