// Compare entire closed contours from independent fits. Keep the original
// contour order. Select by error normalized to the ink of the complete
// character, then refit the assembled character on several pixel grids.
#include "arc_worker.h"

namespace {
using namespace arc_work;
using fit::Mask;
struct Bank {
    vector<Outline> shapes;
    vector<int> gids;
    vector<uint8_t> keep;
    explicit Bank(const fs::path &base, int units) {
        Reader r((base / "source.bgv").c_str());
        check(r.size() == units, "wrong candidate grid");
        int n = r.size();
        shapes.resize(n);
        read_outlines(r, shapes);
        keep.resize(n);
        std::ifstream f(base / "mid.keep", std::ios::binary);
        f.read(reinterpret_cast<char *>(keep.data()), n);
        check(f.good() && f.peek() == EOF, "bad mask");
        std::ifstream t(base / "fit.tsv");
        string line;
        std::getline(t, line);
        for (int i = 0; i < n; i++) {
            check(bool(std::getline(t, line)), "missing ID");
            gids.push_back(std::stoi(line));
        }
        check(!std::getline(t, line), "extra IDs");
    }
};

// The sum of single-contour errors is a local estimate. The budget
// optimizer subsequently measures real byte counts and full mask IoUs.
int price(const Outline &row, bool middle) {
    int bytes = 0;
    V prev{};
    for (auto &p : row) {
        auto b = p.data[0];
        bytes += 1 + arcs::Rotate::bytes(prev, b);
        for (int i : {1, 3, 2})
            if (middle || i != 2) {
                V d = p.data[i];
                bytes += 2 + (d.x < -128 || d.x > 127) + (d.y < -128 || d.y > 127);
            }
        prev = b;
    }
    return bytes;
}

#include "arc_splice.h"
struct Mixer {
    Splice splice;
    Worker worker;
    arcs::Draw draw;
    swept::Study local;
    vector<Outline> options;
    array<Mask, 5> old;
    Mask test;
    double rate;
    int units;
    Mixer(const char *font, int idx, int upm, int peak, int profile, int rounds, double penalty)
        : worker(font, idx, upm, peak, profile, rounds, 10), rate(penalty), units(upm) {
        local.whole = false;
    }
    void reference(const Shape &s, int start, int end, int k) {
        const int px = arcs::Rank::size;
        draw.points.clear();
        draw.tags.clear();
        draw.ends.clear();
        const double scale = px * 64. / 2048;
        const long offset = std::lround(64. * (top_of_em(px) - .88 * px));
        for (int i = start; i <= end; i++) {
            const auto &p = s.pts[i];
            const auto &m = p.m;
            P q = k == 0 ? m[1] : k == 1 ? m[0] : k == 2 ? m[2] : k == 3 ? (m[2] + m[3]) * .5 : m[3];
            draw.points.push_back({std::lround(scale * q.x), std::lround(scale * q.y) + offset});
            draw.tags.push_back(p.tag);
        }
        draw.ends.push_back(end - start);
        draw.bitmap(worker.rank.lib.lib, old[k], px);
    }
    double loss(const Outline &row, bool keep) {
        const auto &rank = worker.rank;
        double error = 0, maximum = 0;
        const double coefficient[5] = {.235, .3, .135, .1, .23};
        for (int k = 0; k < 5; k++) {
            draw.render(rank.lib.lib, row, units, arcs::Rank::size, arcs::Rank::ws[k], rank.knee, keep, test);
            double q = fit::overlap(old[k], test) / 65534.;
            double total = double(old[k].ink) + test.ink;
            double area = (!test.ink || !old[k].ink) ? total : total * (1. - q) / (1. + q);
            double l = 65534. * area / std::max(rank.reference[k].ink, 1u);
            maximum = std::max(maximum, l);
            error += coefficient[k] * l;
        }
        return .88 * error + .12 * maximum;
    }
    void run(const vector<Bank> &banks, int i, const Shape &source, Row &row) {
        row.gid = banks[0].gids[i];
        worker.rank.load(row.gid);
        bool keep = banks[0].keep[i];
        vector<size_t> at(banks.size());
        vector<int> costs(banks.size());
        options.resize(banks.size());
        Outline merged;
        int first = 0;
        for (int end : source.ends) {
            bool same = true;
            for (size_t b = 0; b < banks.size(); b++) {
                auto &part = options[b];
                part.clear();
                auto &in = banks[b].shapes[i];
                do {
                    part.push_back(in.at(at[b]++));
                } while (!(part.back().flags & 128));
                costs[b] = price(part, keep);
                if (b && same) {
                    auto equal = [&](const Vertex &l, const Vertex &r) {
                        if (l.flags != r.flags) return false;
                        for (int k = 0; k < 4; k++)
                            if (l.data[k].x != r.data[k].x || l.data[k].y != r.data[k].y) return false;
                        return true;
                    };
                    same = std::equal(part.begin(), part.end(), options[0].begin(), options[0].end(), equal);
                }
            }
            size_t choice = 0;
            if (!same) {
                for (int k = 0; k < 5; k++)
                    reference(source, first, end, k);
                double best = 1.e32;
                for (size_t b = 0; b < banks.size(); b++) {
                    double score = rate * costs[b] + loss(options[b], keep);
                    if (score >= best) continue;
                    if (local.run(options[b], keep).type) score += 1.e6;
                    if (score < best) {
                        choice = b;
                        best = score;
                    }
                }
            }
            const auto *chosen = &options[choice];
            if (!same && worker.adjust.profile & 1048576) {
                auto value = [&](const Outline &p) { return rate * price(p, keep) + loss(p, keep); };
                const auto &candidate = splice.choose(options, choice, keep, value);
                if (!local.run(candidate, keep).type) chosen = &candidate;
            }
            const auto &selected = *chosen;
            merged.insert(merged.end(), selected.begin(), selected.end());
            first = end + 1;
        }
        for (size_t j = 0; j < banks.size(); j++)
            check(at[j] == banks[j].shapes[i].size(), "extra contour");
        row.keep = worker.rank.keep_medium(merged);
        worker.run(row, source, merged, true);
    }
};
} // namespace
int main(int argc, char **argv) {
    if (argc < 10) {
        std::cerr << "usage: arc_mix FONT INDEX DEST PEAK COST PROFILE ROUNDS BANK1 BANK2 [BANK3 ...]\n";
        return 2;
    }
    constexpr int units = 4096;
    int index = std::stoi(argv[2]), peak = std::stoi(argv[4]), profile = std::stoi(argv[6]),
        rounds = std::stoi(argv[7]);
    double rate = std::stod(argv[5]);
    fs::path dest = argv[3];
    fs::create_directories(dest);
    Library lib;
    Teacher teacher(lib.lib, argv[1], index);
    vector<Bank> banks;
    for (int i = 8; i < argc; i++) {
        banks.emplace_back(argv[i], units);
        check(banks.back().gids == banks.front().gids, "different glyph order");
    }
    int n = int(banks[0].gids.size());
    vector<arc_work::Row> rows(n);
    double start = omp_get_wtime();
    int count = 0, failed = 0;
#pragma omp parallel reduction(+ : failed)
    {
        Mixer mix(argv[1], index, units, peak, profile, rounds, rate);
#pragma omp for schedule(dynamic, 8)
        for (int i = 0; i < n; i++) {
            mix.run(banks, i, teacher.get(banks[0].gids[i], 2048), rows[i]);
            failed += rows[i].edits < 0;
            int k;
#pragma omp atomic capture
            k = ++count;
            if (k % 10000 == 0) std::cout << k << " at " << omp_get_wtime() - start << " s" << std::endl;
        }
    }
    arc_work::save_results(dest, rows, units);
    std::cout << n << " glyphs, " << failed << " unresolved " << omp_get_wtime() - start << " s" << std::endl;
}
