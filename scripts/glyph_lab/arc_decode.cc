// Read the actual OTC in design units, retaining 6 fractional bits.
// Direct normalized knots isolate the encoded gvar deltas from avar
// rounding. Also sample user coordinates through the public axis.
#include "compact_geometry.h"
#include <iostream>
#include <iomanip>
#include <omp.h>
using namespace compact;
namespace {
constexpr int axis = 65536;
struct Sample {
    int value;
    bool normalized;
};
int setAxis(FT_Face face, Sample w, int units) {
    FT_Fixed value = w.value;
    if (w.normalized)
        ftcheck(FT_Set_Var_Blend_Coordinates(face, 1, &value));
    else
        ftcheck(FT_Set_Var_Design_Coordinates(face, 1, &value));
    FT_Fixed actual = 0;
    ftcheck(FT_Get_Var_Blend_Coordinates(face, 1, &actual));
    ftcheck(FT_Set_Pixel_Sizes(face, 0, units));
    check(actual >= -axis && actual <= axis && (!w.normalized || actual == value),
          "unexpected variation coordinate");
    return int(actual);
}
struct Probe {
    long long points = 0;
    long long knots = 0;
    double error = 0;
    int different = 0;
    int worst = 0;
    void measure(FT_Face f, int gid, const Outline &source, bool middle, int normalized, int peak) {
        ftcheck(FT_Load_Glyph(f, gid, FT_LOAD_NO_HINTING | FT_LOAD_NO_AUTOHINT | FT_LOAD_NO_BITMAP));
        const FT_Outline &o = f->glyph->outline;
        check(int(source.size()) == o.n_points, "changed point count");
        bool knot = !normalized || std::abs(normalized) == axis || (middle && normalized == peak);
        int m = 1, k = 1;
        double a = 0, b = 0;
        if (normalized <= 0)
            a = -double(normalized) / axis;
        else if (!middle) {
            m = 3;
            a = double(normalized) / axis;
        } else if (normalized <= peak) {
            m = 2;
            a = double(normalized) / peak;
        } else {
            m = 2;
            k = 3;
            b = double(normalized - peak) / (axis - peak);
            a = 1. - b;
        }
        int contour = 0;
        for (int i = 0; i < o.n_points; i++) {
            const auto &point = source[i];
            check((point.flags & 1) == FT_CURVE_TAG(o.tags[i]), "changed point class");
            check(contour < o.n_contours && ((o.contours[contour] == i) == bool(point.flags & 128)),
                  "changed contour end");
            contour += (point.flags & 128) != 0;
            const auto &p = point.data;
            double x = 64. * (p[0].x + a * p[m].x + b * p[k].x);
            double y = 64. * (p[0].y + a * p[m].y + b * p[k].y);
            auto d = std::max(std::abs(x - o.points[i].x), std::abs(y - o.points[i].y));
            points++;
            if (knot) {
                knots++;
                different += d > 1e-8;
            }
            if (d > error) {
                error = d;
                worst = gid;
            }
        }
        check(contour == o.n_contours, "missing contour");
    }
};
} // namespace
int main(int argc, char **argv) {
    if (argc != 7) {
        std::cerr << "usage: arc_decode FONT FACE SOURCE.bgv MID.keep PEAK REPORT.tsv\n";
        return 2;
    }
    int face = std::stoi(argv[2]), peak = 4 * std::stoi(argv[5]);
    Reader input(argv[3]);
    int units = input.size(), count = input.size();
    check(peak > 0 && peak < axis && units == 4096 && count > 0 && count <= 65535, "bad design space");
    vector<Outline> shapes(count);
    read_outlines(input, shapes);
    std::ifstream in(argv[4], std::ios::binary);
    vector<uint8_t> mid(count);
    in.read(reinterpret_cast<char *>(mid.data()), count);
    check(in.good() && in.peek() == EOF && *std::max_element(mid.begin(), mid.end()) <= 1,
          "midpoint selection");
    vector<Sample> samples = {{-axis, true}, {0, true}, {peak, true}, {axis, true}};
    for (int w = 300; w <= 700; w++)
        samples.push_back({w * axis, false});
    for (double w : {325.5, 377.25, 449.75, 537.5, 585.25, 643.75})
        samples.push_back({int(w * axis), false});
    vector<Probe> reports(samples.size());
    vector<int> actual(samples.size());
#pragma omp parallel
    {
        Library lib;
        Face font(lib.lib, argv[1], face);
        auto f = font.face;
        check(f->units_per_EM == units && f->num_glyphs == count, "wrong face");
#pragma omp for schedule(dynamic, 1)
        for (int i = 0; i < int(samples.size()); i++) {
            int u = setAxis(f, samples[i], units);
            actual[i] = u;
            for (int gid = 0; gid < count; gid++)
                reports[i].measure(f, gid, shapes[gid], mid[gid], u, peak);
        }
    }
    std::ofstream file;
    file.exceptions(std::ios::badbit | std::ios::failbit);
    file.open(argv[6]);
    file << "direct\tinput\tnormalized\tpoints\tat_knots\tdifferent\tmax_error_64\tworst_gid\n";
    file << std::setprecision(14);
    for (int i = 0; i < int(samples.size()); i++) {
        const Probe &r = reports[i];
        file << samples[i].normalized << '\t' << samples[i].value << '\t' << actual[i] << '\t' << r.points
             << '\t' << r.knots << '\t' << r.different << '\t' << r.error << '\t' << r.worst << '\n';
    }
    file.close();
}
