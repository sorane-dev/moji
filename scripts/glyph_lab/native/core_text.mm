// clang++ -std=c++17 -fobjc-arc -framework Foundation -framework CoreText
//         -framework CoreGraphics core_text.mm -o core_text
#import <Foundation/Foundation.h>
#import <CoreText/CoreText.h>
#import <CoreGraphics/CoreGraphics.h>
#include "check.h"

static NSString *ns(const std::string& value) {
    return [NSString stringWithUTF8String:value.c_str()];
}

static double ink(CTFontRef font, CGGlyph glyph) {
    const int size = 640;
    std::vector<unsigned char> a(size * size);
    CGContextRef ctx = CGBitmapContextCreate(a.data(), size, size, 8, size, nullptr,
                                              kCGImageAlphaOnly);
    require(ctx, "bitmap context");
    CGPoint pos = CGPointMake(64, 150);
    CTFontDrawGlyphs(font, &glyph, &pos, 1, ctx);
    CGContextRelease(ctx);
    double sum = 0;
    for (auto v : a) sum += v;
    return sum / 255;
}

static void inspect(const Sample& s) {
    for (const auto& family : {s.en, s.ja}) {
        id font = CFBridgingRelease(CTFontCreateWithName((__bridge CFStringRef)ns(family), 480, nullptr));
        CTFontRef f = (__bridge CTFontRef)font;
        NSString *ps = CFBridgingRelease(CTFontCopyPostScriptName(f));
        NSString *name = CFBridgingRelease(CTFontCopyLocalizedName(f, kCTFontFamilyNameKey, nullptr));
        std::cout << "lookup " << family << " -> " << ps.UTF8String << " localized " << (name.UTF8String ?: "?") << "\n";
    }
}

static Result shape(const Sample& s, const std::string& family, int weight,
                    bool vertical, bool measure) {
    @autoreleasepool {
        NSMutableDictionary *attrs = [@{(__bridge id)kCTFontFamilyNameAttribute:
                                           ns(family)} mutableCopy];
        NSNumber *wght = @(0x77676874);
        if (weight != 400)
            attrs[(__bridge id)kCTFontVariationAttribute] = @{wght: @(weight)};
        CTFontDescriptorRef desc = CTFontDescriptorCreateWithAttributes(
            (__bridge CFDictionaryRef)attrs);
        id font = CFBridgingRelease(CTFontCreateWithFontDescriptor(desc, 480, nullptr));
        CFRelease(desc);
        require(font != nil, "no family");
        NSDictionary *style = @{
            (__bridge id)kCTFontAttributeName: font,
            (__bridge id)kCTLanguageAttributeName: @"ja",
            (__bridge id)kCTVerticalFormsAttributeName: @(vertical)
        };
        NSAttributedString *text = [[NSAttributedString alloc]
            initWithString:ns(s.text) attributes:style];
        id line = CFBridgingRelease(CTLineCreateWithAttributedString(
            (__bridge CFAttributedStringRef)text));
        NSArray *runs = (__bridge NSArray *)CTLineGetGlyphRuns((__bridge CTLineRef)line);
        require([runs count] == 1, "split glyph run");
        CTRunRef run = (__bridge CTRunRef)runs[0];
        NSDictionary *actual = (__bridge NSDictionary *)CTRunGetAttributes(run);
        CTFontRef f = (__bridge CTFontRef)actual[(__bridge id)kCTFontAttributeName];
        NSURL *url = CFBridgingRelease(CTFontCopyAttribute(f, kCTFontURLAttribute));
        NSString *name = CFBridgingRelease(CTFontCopyFamilyName(f));
        require([url.lastPathComponent isEqual:ns(s.file)] &&
                ([name isEqual:ns(s.en)] || [name isEqual:ns(s.ja)]),
                std::string("substituted ") + (name.UTF8String ?: "?"));
        NSDictionary *axes = CFBridgingRelease(CTFontCopyVariation(f));
        require(CTRunGetGlyphCount(run) == 1, "multiple glyphs");
        CGGlyph glyph;
        CTRunGetGlyphs(run, CFRangeMake(0, 1), &glyph);
        return {glyph, axes[wght] ? [axes[wght] doubleValue] : 400.,
                measure ? ink(f, glyph) : 0};
    }
}

int main() {
    @autoreleasepool {
        try {
            auto samples = cases();
            std::set<std::string> loaded;
            for (const auto& s : samples) {
                if (!loaded.insert(s.file).second) continue;
                NSURL *url = [NSURL fileURLWithPath:ns(s.file)];
                CFErrorRef error = nullptr;
                if (!CTFontManagerRegisterFontsForURL((__bridge CFURLRef)url,
                                                       kCTFontManagerScopeProcess, &error)) {
                    NSError *e = CFBridgingRelease(error);
                    throw std::runtime_error(s.file + ": " + e.description.UTF8String);
                }
            }
            require(loaded.size() == 8, "missing collection");
            std::set<std::string> seen;
            for (const auto& s : samples)
                if (seen.insert(s.en).second) inspect(s);
            test(samples, shape);
        } catch (const std::exception& e) {
            std::cerr << e.what() << "\n";
            return 1;
        }
    }
}
