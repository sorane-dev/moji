#include "arc_sweep.h"
#include <omp.h>
#include <iostream>
using namespace compact;
int main(int argc, char **argv) {
    if (argc != 4 && argc != 5) {
        std::cerr << "usage: arc_sweep SOURCE.bgv MID.keep REPORT.tsv [MARGIN]\n";
        return 2;
    }
    double margin = argc == 5 ? std::stod(argv[4]) : 0;
    check(margin >= 0 && margin < 1, "invalid margin");
    Reader r(argv[1]);
    int units = r.size(), n = r.size();
    check(units >= 1024 && units <= 8192 && n > 0 && n <= 65535, "invalid input");
    vector<Outline> shapes(n);
    read_outlines(r, shapes);
    std::ifstream keep(argv[2], std::ios::binary);
    vector<uint8_t> flags(n);
    keep.read(reinterpret_cast<char *>(flags.data()), n);
    check(keep.good() && keep.peek() == EOF, "midpoint mask");
    for (auto v : flags)
        check(v < 2, "bad midpoint flag");
    vector<swept::Finding> result(n);
    auto start = omp_get_wtime();
#pragma omp parallel
    {
        swept::Study audit;
        audit.margin = margin;
#pragma omp for schedule(dynamic, 32)
        for (int i = 0; i < n; i++)
            result[i] = audit.run(shapes[i], flags[i]);
    }
    std::ofstream report;
    report.exceptions(std::ios::badbit | std::ios::failbit);
    report.open(argv[3]);
    report << "gid\tstatus\tpointA\tpointB\tstart\tend\tfactor\n";
    vector<int> tally(6);
    for (int i = 0; i < n; i++) {
        auto r = result[i];
        tally[r.type]++;
        report << i << '\t' << r.type << '\t' << r.a << '\t' << r.b << '\t' << weights[r.first] << '\t'
               << weights[r.last] << '\t' << r.t << '\n';
    }
    std::cout << "passes, collapse, cusp, short, pair, area:";
    for (int x : tally)
        std::cout << " " << x;
    std::cout << " in " << omp_get_wtime() - start << " s" << std::endl;
}
