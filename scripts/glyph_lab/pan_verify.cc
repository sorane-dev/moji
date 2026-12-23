// Independent readback for CFF1 Regular and every integer CFF2 instance.
// Run on the files after compilation. A flattened-cubic intersection check
// is diagnostic, not a proof about all real (fractional) axis locations.
#include "pan_curve_check.h"
#include <ft2build.h>
#include FT_FREETYPE_H
#include FT_MULTIPLE_MASTERS_H
#include FT_OUTLINE_H
#include <algorithm>
#include <array>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <fstream>
#include <iostream>
#include <limits>
#include <numeric>
#include <stdexcept>
#include <string>
#include <vector>

namespace {
using std::min;
using std::max;
using std::vector;
using std::array;

void checked(FT_Error value, const char *message) {
    if (value) throw std::runtime_error(std::string(message)+" ("+std::to_string(value)+")");
}
struct Face {
    FT_Face v = nullptr;
    Face(FT_Library lib, const char* path) {
        checked(FT_New_Face(lib,path,0,&v),"cannot open face");
        if (v->units_per_EM!=16384) throw std::runtime_error("wrong UPEM");
    }
    Face(const Face&)=delete;
    ~Face(){FT_Done_Face(v);}
    void set(int weight) {
        FT_Fixed x=weight*65536L;
        checked(FT_Set_Var_Design_Coordinates(v,1,&x),"set axis");
        FT_Fixed y=-1;
        checked(FT_Get_Var_Design_Coordinates(v,1,&y),"check axis");
        if(x!=y) throw std::runtime_error("weight was clamped");
    }
    const FT_Outline& load(int gid) {
        checked(FT_Load_Glyph(v,gid,FT_LOAD_NO_SCALE|FT_LOAD_NO_HINTING|FT_LOAD_NO_BITMAP),"read outline");
        if(v->glyph->format!=FT_GLYPH_FORMAT_OUTLINE) throw std::runtime_error("not an outline");
        checked(FT_Outline_Check(&v->glyph->outline),"invalid outline");
        return v->glyph->outline;
    }
    int ink(int gid,int size){
        checked(FT_Set_Pixel_Sizes(v,0,size),"set pixel size");
        checked(FT_Load_Glyph(v,gid,FT_LOAD_NO_HINTING|FT_LOAD_NO_BITMAP|FT_LOAD_RENDER),"raster");
        auto &b=v->glyph->bitmap;
        if(b.pixel_mode!=FT_PIXEL_MODE_GRAY||b.pitch<0)throw std::runtime_error("unsupported coverage");
        int total=0;
        for(unsigned y=0;y<b.rows;y++){
            auto p=b.buffer+y*b.pitch;
            for(unsigned x=0;x<b.width;x++) total+=p[x];
        }
        return total;
    }
};

using namespace pan_curves;

struct Segment {Cubic curve;Box bounds;int next;};
struct Shape {
    vector<Segment> segments;
    vector<int> order;
    vector<int> winding;
    bool degenerate;
    double area;
    void read(const FT_Outline& o,bool geometry){
        segments.clear(); winding.clear(); degenerate=false; area=0;
        auto at=[&](int i){return P{double(o.points[i].x),double(o.points[i].y)};};
        auto tag=[&](int i){return FT_CURVE_TAG(o.tags[i]);};
        int first=0;
        for(int k=0;k<o.n_contours;k++) {
            int end=o.contours[k];
            if(end<first||tag(first)!=FT_CURVE_TAG_ON)throw std::runtime_error("bad ring start");
            int first_seg=static_cast<int>(segments.size());
            double ink=0;
            for(int i=first;i<=end;){
                int j=i+1;
                int next=j>end?first:j;
                P a=at(i);
                bool line=tag(next)==FT_CURVE_TAG_ON;
                Cubic c{a,a,at(next),at(next),true};
                if(!line){
                    if(j+1>end||tag(j)!=FT_CURVE_TAG_CUBIC||tag(j+1)!=FT_CURVE_TAG_CUBIC)
                        throw std::runtime_error("bad cubic");
                    next=j+2>end?first:j+2;
                    if(tag(next)!=FT_CURVE_TAG_ON)throw std::runtime_error("bad end");
                    c={a,at(j),at(j+1),at(next),false};
                }
                if(c.a!=c.d||c.a!=c.b||c.c!=c.d) {
                    if(geometry)segments.push_back({c,c.box(),static_cast<int>(segments.size())+1});
                    ink+=c.area();
                }
                i=j+(line?0:2);
            }
            if(ink==0)degenerate=true;
            winding.push_back((ink>0)-(ink<0));
            if(geometry&&static_cast<int>(segments.size())>first_seg)segments.back().next=first_seg;
            area+=ink;
            first=end+1;
        }
    }
    bool intersects(){
        int n=static_cast<int>(segments.size());
        order.resize(n);
        std::iota(order.begin(),order.end(),0);
        std::sort(order.begin(),order.end(),[&](int a,int b){return segments[a].bounds.x0<segments[b].bounds.x0;});
        for(int i=0;i<n;i++){
            const auto &p=segments[order[i]];
            if(loop(p.curve))return true;
            for(int j=i+1;j<n;j++){
                const auto &q=segments[order[j]];
                if(q.bounds.x0>p.bounds.x1)break;
                if(p.bounds.y0>q.bounds.y1||p.bounds.y1<q.bounds.y0)continue;
                if(p.next==order[j]) {if(conflict(p.curve,q.curve,true))return true;}
                else if(q.next==order[i]) {if(conflict(q.curve,p.curve,true))return true;}
                else if(conflict(p.curve,q.curve,false))return true;
            }
        }
        return false;
    }
};

bool identical(const FT_Outline& a,const FT_Outline& b) {
    return a.n_points==b.n_points&&a.n_contours==b.n_contours&&
           (a.n_points==0||(!std::memcmp(a.points,b.points,a.n_points*sizeof(*a.points))&&
             !std::memcmp(a.tags,b.tags,a.n_points*sizeof(*a.tags))&&
             !std::memcmp(a.contours,b.contours,a.n_contours*sizeof(*a.contours))));
}
struct Status {
    vector<int> signs;
    int points=0;
    int bad=0,bad_weight=0,intersections=0,cross_at=0;
    int count_diff=0,num_reversals=0;
    std::int64_t width=0;
    double prior=0,largest_drop=0;
    array<double,5> area{};
    array<int,5> small{},large{};
    void flag(int w) { if(!bad)bad_weight=w; ++bad; }
};
void program(FT_Library lib,char** argv) {
    Face base(lib,argv[1]),axis(lib,argv[2]);
    if(base.v->num_glyphs!=axis.v->num_glyphs||!FT_HAS_MULTIPLE_MASTERS(axis.v))
        throw std::runtime_error("mismatched files");
    int first=std::stoi(argv[4]),last=std::stoi(argv[5]),stride=std::stoi(argv[6]);
    int geometry=std::stoi(argv[7]);
    if(!last)last=axis.v->num_glyphs;
    if(first<0||last>axis.v->num_glyphs||first>=last||stride<=0||100%stride||geometry<0)
        throw std::runtime_error("invalid span or interval");
    vector<Status> status(last-first);
    Shape shape;
    axis.set(400);
    for(int g=first;g<last;g++) {
        const auto& ref=base.load(g);
        const auto& other=axis.load(g);
        auto& s=status[g-first];
        if(!identical(ref,other)||base.v->glyph->advance.x!=axis.v->glyph->advance.x)
            throw std::runtime_error("Regular mismatch at "+std::to_string(g));
        shape.read(ref,false);
        s.signs=shape.winding;
        s.points=ref.n_points;
        s.width=base.v->glyph->advance.x;
    }
    for(int w=300;w<=700;w+=stride){
        axis.set(w);
        bool instance=w%100==0;
        bool health=geometry>0&&w%geometry==0;
        for(int g=first;g<last;g++){
            auto &s=status[g-first];
            const auto& o=axis.load(g);
            if(s.width!=axis.v->glyph->advance.x)s.flag(w);
            if(s.points==0) {
                if(o.n_points||o.n_contours)s.flag(w);
                continue;
            }
            shape.read(o,health);
            if(shape.winding!=s.signs||shape.degenerate||!shape.area)s.flag(w);
            if(s.points!=o.n_points)++s.count_diff;
            if(g&&health&&shape.intersects()){
                if(!s.intersections)s.cross_at=w;
                ++s.intersections;
            }
            double coverage=std::abs(shape.area)/20.;
            if(coverage<s.prior){
                s.largest_drop=max(s.largest_drop,(s.prior-coverage)/s.prior);
                ++s.num_reversals;
            }
            s.prior=coverage;
            if(instance){
                int i=w/100-3;
                s.area[i]=coverage;
                s.small[i]=axis.ink(g,24);
                s.large[i]=axis.ink(g,128);
            }
        }
        if(w%50==0)std::cout<<"weight "<<w<<" done "<<(last-first)<<std::endl;
    }
    std::ofstream file(argv[3]);
    if(!file)throw std::runtime_error("open output");
    file<<"gid\tpoints\tloops\tbad\tbad_at\thits\thit_at\tcount_changes\treversals\tdrop";
    for(auto name:{"a","s","m"})
        for(int w=300;w<=700;w+=100)file<<'\t'<<name<<w;
    file<<'\n';
    file.precision(12);
    int flagged=0,intersections=0;
    for(int g=first;g<last;g++){
        auto& s=status[g-first];
        file<<g<<'\t'<<s.points<<'\t'<<s.signs.size()<<'\t'<<s.bad<<'\t'<<s.bad_weight
            <<'\t'<<s.intersections<<'\t'<<s.cross_at<<'\t'<<s.count_diff
            <<'\t'<<s.num_reversals<<'\t'<<s.largest_drop;
        for(auto x:s.area)file<<'\t'<<x;
        for(auto x:s.small) file<<'\t'<<x;
        for(auto x:s.large) file<<'\t'<<x;
        file<<'\n';
        flagged+=(s.bad>0);
        intersections+=(s.intersections>0);
    }
    file.close();
    if(!file)throw std::runtime_error("output truncated");
    std::cout<<"summary "<<first<<".."<<last<<" problems "<<flagged<<" intersections "<<intersections<<std::endl;
}
}
int main(int argc,char** argv){
    if(argc!=8){
        std::cerr<<"Usage: pan_verify reg.otf axis.otf out.tsv first end stride geometry_interval\n";
        return 2;
    }
    FT_Library lib=nullptr;
    try {
        checked(FT_Init_FreeType(&lib),"init");
        program(lib,argv);
        FT_Done_FreeType(lib);
        return 0;
    }catch(std::exception& e){
        std::cerr<<e.what()<<'\n';
        if(lib)FT_Done_FreeType(lib);
        return 1;
    }
}
