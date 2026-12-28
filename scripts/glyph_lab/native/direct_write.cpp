// cl /EHsc /std:c++17 /utf-8 direct_write.cpp dwrite.lib d2d1.lib
#define NOMINMAX
#include <windows.h>
#include <d2d1.h>
#include <dwrite_3.h>
#include <wrl.h>
#include <filesystem>
#include "check.h"
using Microsoft::WRL::ComPtr;

static void check(HRESULT hr) {
    if (FAILED(hr)) throw std::runtime_error("HRESULT " + std::to_string(hr));
}

static std::wstring wide(const std::string& s) {
    int n = MultiByteToWideChar(CP_UTF8, MB_ERR_INVALID_CHARS, s.c_str(), -1, nullptr, 0);
    require(n > 0, "invalid UTF-8");
    std::wstring result(n, 0);
    MultiByteToWideChar(CP_UTF8, MB_ERR_INVALID_CHARS, s.c_str(), -1, result.data(), n);
    result.pop_back();
    return result;
}

// Capture the actual layout result, including fallback and vertical substitutions.
class Capture : public Microsoft::WRL::RuntimeClass<
        Microsoft::WRL::RuntimeClassFlags<Microsoft::WRL::ClassicCom>,
        Microsoft::WRL::ChainInterfaces<IDWriteTextRenderer1, IDWriteTextRenderer,
                                       IDWritePixelSnapping>> {
public:
    ComPtr<IDWriteFontFace5> face;
    UINT16 glyph = 0;
    HRESULT STDMETHODCALLTYPE IsPixelSnappingDisabled(void*, BOOL* out) override {
        *out = TRUE;
        return S_OK;
    }
    HRESULT STDMETHODCALLTYPE GetCurrentTransform(void*, DWRITE_MATRIX* out) override {
        *out = {1, 0, 0, 1, 0, 0};
        return S_OK;
    }
    HRESULT STDMETHODCALLTYPE GetPixelsPerDip(void*, FLOAT* out) override {
        *out = 1;
        return S_OK;
    }
    HRESULT record(const DWRITE_GLYPH_RUN* run) {
        if (face || run->glyphCount != 1) return E_UNEXPECTED;
        glyph = run->glyphIndices[0];
        return run->fontFace->QueryInterface(IID_PPV_ARGS(&face));
    }
    HRESULT STDMETHODCALLTYPE DrawGlyphRun(void*, FLOAT, FLOAT, DWRITE_MEASURING_MODE,
            const DWRITE_GLYPH_RUN* run, const DWRITE_GLYPH_RUN_DESCRIPTION*,
            IUnknown*) override { return record(run); }
    HRESULT STDMETHODCALLTYPE DrawGlyphRun(void*, FLOAT, FLOAT, DWRITE_GLYPH_ORIENTATION_ANGLE,
            DWRITE_MEASURING_MODE, const DWRITE_GLYPH_RUN* run,
            const DWRITE_GLYPH_RUN_DESCRIPTION*, IUnknown*) override { return record(run); }

    HRESULT STDMETHODCALLTYPE DrawUnderline(void*, FLOAT, FLOAT,
        const DWRITE_UNDERLINE*, IUnknown*) override { return E_UNEXPECTED; }
    HRESULT STDMETHODCALLTYPE DrawUnderline(void*, FLOAT, FLOAT, DWRITE_GLYPH_ORIENTATION_ANGLE,
        const DWRITE_UNDERLINE*, IUnknown*) override { return E_UNEXPECTED; }
    HRESULT STDMETHODCALLTYPE DrawStrikethrough(void*, FLOAT, FLOAT,
        const DWRITE_STRIKETHROUGH*, IUnknown*) override { return E_UNEXPECTED; }
    HRESULT STDMETHODCALLTYPE DrawStrikethrough(void*, FLOAT, FLOAT,
        DWRITE_GLYPH_ORIENTATION_ANGLE, const DWRITE_STRIKETHROUGH*, IUnknown*) override {
        return E_UNEXPECTED;
    }
    HRESULT STDMETHODCALLTYPE DrawInlineObject(void*, FLOAT, FLOAT, IDWriteInlineObject*,
        BOOL, BOOL, IUnknown*) override { return E_UNEXPECTED; }
    HRESULT STDMETHODCALLTYPE DrawInlineObject(void*, FLOAT, FLOAT, DWRITE_GLYPH_ORIENTATION_ANGLE,
        IDWriteInlineObject*, BOOL, BOOL, IUnknown*) override { return E_UNEXPECTED; }
};

static std::filesystem::path source(IDWriteFontFace5* face) {
    UINT32 n = 1;
    ComPtr<IDWriteFontFile> file;
    check(face->GetFiles(&n, &file));
    ComPtr<IDWriteFontFileLoader> base;
    ComPtr<IDWriteLocalFontFileLoader> loader;
    check(file->GetLoader(&base));
    check(base.As(&loader));
    const void* key;
    UINT32 bytes, len;
    check(file->GetReferenceKey(&key, &bytes));
    check(loader->GetFilePathLengthFromKey(key, bytes, &len));
    std::vector<WCHAR> path(len + 1);
    check(loader->GetFilePathFromKey(key, bytes, path.data(), len + 1));
    return path.data();
}

static double ink(ID2D1Factory* d2d, Capture* result) {
    ComPtr<ID2D1PathGeometry> path;
    ComPtr<ID2D1GeometrySink> sink;
    check(d2d->CreatePathGeometry(&path));
    check(path->Open(&sink));
    check(result->face->GetGlyphRunOutline(480, &result->glyph, nullptr, nullptr,
                                           1, FALSE, FALSE, sink.Get()));
    check(sink->Close());
    FLOAT area;
    check(path->ComputeArea(nullptr, 0.04f, &area));
    return area;
}

int main() {
    SetConsoleOutputCP(CP_UTF8);
    try {
        auto samples = cases();
        ComPtr<IDWriteFactory6> factory;
        check(DWriteCreateFactory(DWRITE_FACTORY_TYPE_ISOLATED, __uuidof(IDWriteFactory6),
                                  reinterpret_cast<IUnknown**>(factory.GetAddressOf())));
        ComPtr<ID2D1Factory> d2d;
        check(D2D1CreateFactory(D2D1_FACTORY_TYPE_SINGLE_THREADED, d2d.GetAddressOf()));
        ComPtr<IDWriteFontSetBuilder2> builder;
        check(factory->CreateFontSetBuilder(&builder));
        std::set<std::string> added;
        for (const auto& s : samples) {
            if (added.insert(s.file).second)
                check(builder->AddFontFile(std::filesystem::absolute(s.file).c_str()));
        }
        ComPtr<IDWriteFontSet> fonts;
        check(builder->CreateFontSet(&fonts));
        ComPtr<IDWriteFontCollection2> families;
        check(factory->CreateFontCollectionFromFontSet(fonts.Get(),
              DWRITE_FONT_FAMILY_MODEL_TYPOGRAPHIC, &families));
        require(families->GetFontFamilyCount() == family_count(samples), "missing families");
        test(samples, [&](const Sample& s, const std::string& name, int weight,
                          bool vertical, bool measure) -> Result {
            DWRITE_FONT_AXIS_VALUE axis{DWRITE_FONT_AXIS_TAG_WEIGHT, FLOAT(weight)};
            ComPtr<IDWriteTextFormat3> format;
            check(factory->CreateTextFormat(wide(name).c_str(), families.Get(), &axis,
                   weight == 400 ? 0 : 1, 480, L"ja-JP", &format));
            if (vertical) {
                check(format->SetReadingDirection(DWRITE_READING_DIRECTION_TOP_TO_BOTTOM));
                check(format->SetFlowDirection(DWRITE_FLOW_DIRECTION_RIGHT_TO_LEFT));
            }
            auto str = wide(s.text);
            ComPtr<IDWriteTextLayout> layout;
            check(factory->CreateTextLayout(str.data(), UINT32(str.size()), format.Get(),
                                            2048, 2048, &layout));
            auto result = Microsoft::WRL::Make<Capture>();
            check(layout->Draw(nullptr, result.Get(), 0, 0));
            auto face = result->face.Get();
            require(face, "layout did not render");
            const auto actual = source(face);
            require(face->GetIndex() == UINT32(s.face) &&
                    std::filesystem::equivalent(actual, s.file),
                    "substituted " + actual.filename().u8string() + " #" +
                    std::to_string(face->GetIndex()));
            if (!s.variable) {
                require(!face->HasVariations() && face->GetWeight() == DWRITE_FONT_WEIGHT_REGULAR,
                        "expected static Regular");
                return {result->glyph, 400., measure ? ink(d2d.Get(), result.Get()) : 0};
            }
            std::vector<DWRITE_FONT_AXIS_VALUE> values(face->GetFontAxisValueCount());
            check(face->GetFontAxisValues(values.data(), UINT32(values.size())));
            for (auto v : values) {
                if (v.axisTag == DWRITE_FONT_AXIS_TAG_WEIGHT)
                    return {result->glyph, v.value, measure ? ink(d2d.Get(), result.Get()) : 0};
            }
            throw std::runtime_error("missing weight axis");
        });
    } catch (const std::exception& e) {
        std::cerr << e.what() << "\n";
        return 1;
    }
}
