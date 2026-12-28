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

// Core Text distinguishes a menu label from a family identifier. Build
// the Japanese menu using the actual OS list, without our own name table.
static std::map<std::string, std::string> menu;

static void read_menu(size_t expected) {
    NSArray *families = CFBridgingRelease(CTFontManagerCopyAvailableFontFamilyNames());
    for (NSString *family in families) {
        if (![family hasPrefix:@"Bunsen "]) continue;
        id font = CFBridgingRelease(CTFontCreateWithName((__bridge CFStringRef)family,
                                                          480, nullptr));
        CTFontRef f = (__bridge CTFontRef)font;
        NSString *label = CFBridgingRelease(CTFontCopyLocalizedName(f, kCTFontFamilyNameKey,
                                                                    nullptr));
        require(label && menu.emplace(label.UTF8String, family.UTF8String).second,
                "duplicate or missing Japanese menu label");
        std::cout << "menu " << label.UTF8String << " -> " << family.UTF8String << "\n";
    }
    require(menu.size() == expected, "missing menu entry (use -AppleLanguages '(ja,en)')");
}

static Result shape(const Sample& s, const std::string& family, int weight,
                    bool vertical, bool measure) {
    @autoreleasepool {
        const auto& identifier = family == s.ja ? menu.at(family) : family;
        require(identifier == s.en, "menu points at wrong family");
        NSMutableDictionary *attrs = [@{(__bridge id)kCTFontFamilyNameAttribute:
                                           ns(identifier)} mutableCopy];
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
        if (!s.variable) {
            NSArray *available = CFBridgingRelease(CTFontCopyVariationAxes(f));
            require(available.count == 0, "expected static Regular");
        }
        require(CTRunGetGlyphCount(run) == 1, "multiple glyphs");
        CGGlyph glyph;
        CTRunGetGlyphs(run, CFRangeMake(0, 1), &glyph);
        return {glyph, axes[wght] ? [axes[wght] doubleValue] : 400.,
                measure ? ink(f, glyph) : 0};
    }
}

// Draw the same glyph at all tested weights on a single PDF
// page. Re-open that page with Quartz to catch weight aliasing at export.
static void print_sample(const Sample& sample) {
    @autoreleasepool {
        const int count = int(sample.weights().size());
        CGRect page = CGRectMake(0, 0, count * 24, 24);
        NSMutableData *data = [NSMutableData data];
        CGDataConsumerRef consumer = CGDataConsumerCreateWithCFData(
            (__bridge CFMutableDataRef)data);
        CGContextRef context = CGPDFContextCreate(consumer, &page, nullptr);
        CGDataConsumerRelease(consumer);
        require(context, "PDF context");
        CGPDFContextBeginPage(context, nullptr);
        int cell = 0;
        for (int weight : sample.weights()) {
            NSMutableDictionary *attrs = [@{(__bridge id)kCTFontFamilyNameAttribute:
                                                ns(sample.en)} mutableCopy];
            if (sample.variable)
                attrs[(__bridge id)kCTFontVariationAttribute] = @{@(0x77676874): @(weight)};
            CTFontDescriptorRef desc = CTFontDescriptorCreateWithAttributes(
                (__bridge CFDictionaryRef)attrs);
            id font = CFBridgingRelease(CTFontCreateWithFontDescriptor(desc, 12, nullptr));
            CFRelease(desc);
            NSAttributedString *str = [[NSAttributedString alloc]
                initWithString:ns(sample.text) attributes:@{(__bridge id)kCTFontAttributeName:font}];
            CTLineRef line = CTLineCreateWithAttributedString((__bridge CFAttributedStringRef)str);
            CGContextSetTextPosition(context, 6 + 24 * cell++, 8);
            CTLineDraw(line, context);
            CFRelease(line);
        }
        CGPDFContextEndPage(context);
        CGPDFContextClose(context);
        CGContextRelease(context);
        CGDataProviderRef provider = CGDataProviderCreateWithCFData((__bridge CFDataRef)data);
        CGPDFDocumentRef doc = CGPDFDocumentCreateWithProvider(provider);
        CGDataProviderRelease(provider);
        require(doc && CGPDFDocumentGetNumberOfPages(doc) == 1, "unreadable PDF");
        constexpr int side = 24 * 8;
        std::vector<unsigned char> pixels(count * side * side, 255);
        CGColorSpaceRef gray = CGColorSpaceCreateDeviceGray();
        context = CGBitmapContextCreate(pixels.data(), count * side, side, 8, count * side,
                                         gray, kCGImageAlphaNone);
        CGColorSpaceRelease(gray);
        require(context, "print bitmap");
        CGContextScaleCTM(context, 8, 8);
        CGContextDrawPDFPage(context, CGPDFDocumentGetPage(doc, 1));
        CGContextRelease(context);
        CGPDFDocumentRelease(doc);
        std::vector<int> totals(count, 0);
        for (int i = 0; i < int(pixels.size()); ++i)
            totals[(i / side) % count] += 255 - pixels[i];
        int previous = 0;
        std::cout << "Quartz PDF " << sample.en;
        for (const int sum : totals) {
            std::cout << " " << sum;
            require(sum > previous, "PDF weight regression in " + sample.en);
            previous = sum;
        }
        std::cout << "\n";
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
            read_menu(family_count(samples));
            test(samples, shape);
            std::set<std::string> printed;
            for (const auto& sample : samples)
                if (printed.insert(sample.en).second) print_sample(sample);
        } catch (const std::exception& e) {
            std::cerr << e.what() << "\n";
            return 1;
        }
    }
}
