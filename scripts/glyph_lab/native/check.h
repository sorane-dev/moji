// Test the files loaded by the platform shaper, not just cmap or the name table.
#pragma once
#include <algorithm>
#include <cmath>
#include <fstream>
#include <iostream>
#include <map>
#include <set>
#include <stdexcept>
#include <string>
#include <vector>

struct Sample {
    std::string file, en, ja, postscript, text;
    int face, horizontal, vertical;
    bool variable;
    std::vector<int> weights() const {
        if (variable) return {300, 400, 473, 500, 600, 700};
        return {400};
    }
};

inline void require(bool ok, const std::string& reason) {
    if (!ok) throw std::runtime_error(reason);
}

inline std::vector<Sample> cases() {
    std::ifstream in("cases.tsv");
    std::vector<Sample> result;
    std::set<std::string> families, files;
    size_t fields = 0, fixed = 0;
    std::string generation;
    std::string line;
    while (std::getline(in, line)) {
        std::vector<std::string> row;
        size_t start = 0;
        for (size_t pos = 0; pos <= line.size(); ++pos) {
            if (pos == line.size() || line[pos] == '\t') {
                row.emplace_back(line.substr(start, pos - start));
                start = pos + 1;
            }
        }
        if (!fields) fields = row.size();
        require(row.size() == fields && (fields == 8 ||
                ((fields == 9 || fields == 10) && (row[8] == "static" || row[8] == "vf"))),
                "invalid case");
        if (fields == 10) {
            if (generation.empty()) generation = row[9];
            require((row[9] == "stable" || row[9] == "candidate") && row[9] == generation,
                    "mixed versions in a same-name test");
        }
        const bool variable = fields == 8 || row[8] == "vf";
        fixed += !variable;
        files.insert(row[0]);
        families.insert(row[2]);
        result.push_back({row[0], row[2], row[3], row[4], row[5],
                          std::stoi(row[1]), std::stoi(row[6]), std::stoi(row[7]), variable});
    }
    if (fields == 10) {
        const bool stable = generation == "stable";
        require(result.size() == (stable ? 48 : 68) && files.size() == 2 &&
                families.size() == 4 && fixed == (stable ? 0 : 34), "missing migration samples");
    } else if (fields == 9) {
        require(result.size() == 48 && files.size() == 4 && families.size() == 8 &&
                fixed == 17, "missing preview samples");
    } else {
        require(result.size() == 64 && files.size() == 8 && families.size() == 20,
                "missing samples");
    }
    return result;
}

inline size_t family_count(const std::vector<Sample>& samples) {
    std::set<std::string> names;
    for (const auto& s : samples) names.insert(s.en);
    return names.size();
}

struct Result {
    int gid;
    double weight;
    double ink;
};

template<typename Shaper>
inline void test(const std::vector<Sample>& samples, Shaper shape) {
    std::map<std::string, std::map<int, double>> areas;
    std::map<std::string, size_t> expected_weights;
    int runs = 0, failed = 0;
    std::map<std::string, int> reasons;
    for (const auto& s : samples) {
        const bool first = !areas.count(s.en);
        expected_weights[s.en] = s.weights().size();
        for (int weight : s.weights()) {
            for (const auto& family : {s.en, s.ja}) {
                for (bool vertical : {false, true}) {
                    ++runs;
                    try {
                        const bool measure = first && !vertical && family == s.en;
                        const auto r = shape(s, family, weight, vertical, measure);
                        const auto expected = vertical ? s.vertical : s.horizontal;
                        require(r.gid == expected, "expected gid " + std::to_string(expected)
                                + ", received " + std::to_string(r.gid));
                        require(std::abs(r.weight - weight) < 0.1,
                                "actual wght " + std::to_string(r.weight));
                        if (measure) {
                            require(r.ink > 0, "empty outline");
                            areas[s.en][weight] = r.ink;
                        }
                    } catch (const std::exception& e) {
                        ++reasons[family + " " + e.what()];
                        if (++failed <= 4)
                            std::cerr << family << " " << s.text << " " << weight
                                      << (vertical ? " vertical " : " horizontal ")
                                      << e.what() << "\n";
                    }
                }
            }
        }
    }
    std::cout << runs << " native selections and layouts, " << failed << " failures\n";
    for (const auto& [reason, count] : reasons)
        std::cerr << count << "x " << reason << "\n";
    require(failed == 0 && areas.size() == family_count(samples), "native shaping");
    for (const auto& [name, weights] : areas) {
        require(weights.size() == expected_weights.at(name), "missing sample " + name);
        double last = 0;
        std::cout << name << "  ";
        for (const auto& [w, area] : weights) {
            std::cout << w << "=" << area << " ";
            require(area > last, "non-increasing ink at " + name + " " + std::to_string(w));
            last = area;
        }
        std::cout << "\n";
    }
}
