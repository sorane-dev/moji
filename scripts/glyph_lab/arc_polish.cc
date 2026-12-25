#include "arc_worker.h"
using namespace arc_work;
int main(int argc, char **argv) {
    if (argc != 9) {
        std::cerr << "usage: arc_polish FONT INDEX SOURCE OUT KNEE PROFILE ROUNDS STEP\n";
        return 2;
    }
    const int index = std::stoi(argv[2]), peak = std::stoi(argv[5]), profile = std::stoi(argv[6]),
              iterations = std::stoi(argv[7]), step = std::stoi(argv[8]);
    const fs::path root = argv[3], out = argv[4];
    fs::create_directories(out);
    Reader r((root / "source.bgv").c_str());
    int units = r.size(), n = r.size();
    check(step > 0 && 100 % step == 0 && units >= 1024 && units <= 8192 && n > 0 && n <= 65535,
          "invalid parameters");
    vector<Outline> glyphs(n);
    read_outlines(r, glyphs);
    Library lib;
    Teacher source(lib.lib, argv[1], index);
    vector<Row> rows(n);
    std::ifstream input(root / "fit.tsv");
    std::ifstream mask(root / "mid.keep", std::ios::binary);
    bool sparse = bool(input);
    string line;
    if (sparse) std::getline(input, line);
    for (int i = 0; i < n; i++) {
        int gid = i, k = mask.get();
        check(k == 0 || k == 1, "bad keep");
        if (sparse) {
            check(bool(std::getline(input, line)), "missing row");
            gid = std::stoi(line);
        } else
            check(n + 1 == int(source.offsets.size()), "missing IDs");
        rows[i].gid = gid;
        rows[i].keep = k;
    }
    check(mask.peek() == EOF, "extra keep bits");
    double start = omp_get_wtime();
    int failed = 0, edited = 0, done = 0;
#pragma omp parallel reduction(+ : edited, failed)
    {
        Worker w(argv[1], index, units, peak, profile, iterations, step);
#pragma omp for schedule(dynamic, 8)
        for (int i = 0; i < n; i++) {
            auto &e = rows[i];
            w.run(e, source.get(e.gid, 2048), glyphs[i]);
            edited += e.edits > 0;
            failed += e.edits < 0;
            int count;
#pragma omp atomic capture
            count = ++done;
            if (count % 10000 == 0)
                std::cout << count << " at " << omp_get_wtime() - start << " s" << std::endl;
        }
    }
    save_results(out, rows, units);
    std::cout << n << " glyphs, " << edited << " repaired, " << failed << " unresolved, "
              << omp_get_wtime() - start << " s" << std::endl;
}
