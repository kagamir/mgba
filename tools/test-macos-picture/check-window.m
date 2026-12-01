// Inspect the pixels WindowServer has for this process's game window.
#import <AppKit/AppKit.h>
#import <CoreGraphics/CoreGraphics.h>
#include <dispatch/dispatch.h>
#include <dlfcn.h>
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <unistd.h>

typedef CGImageRef (*WindowImage)(CGRect, CGWindowListOption, CGWindowID, CGWindowImageOption);

// The public 2d-wrap GBA test draws white and green 8x8 squares side by
// side on black. Its baseline PNG has two such pairs near the middle.
static BOOL hasSprite(CGImageRef image) {
    size_t w = CGImageGetWidth(image), h = CGImageGetHeight(image);
    if (w < 240 || h < 160) return NO;
    uint8_t *rgb = calloc(w * h, 4);
    CGColorSpaceRef space = CGColorSpaceCreateDeviceRGB();
    CGContextRef ctx = CGBitmapContextCreate(rgb, w, h, 8, w * 4, space,
        kCGImageAlphaPremultipliedLast | kCGBitmapByteOrder32Big);
    CGColorSpaceRelease(space);
    if (!ctx) { free(rgb); return NO; }
    CGContextDrawImage(ctx, CGRectMake(0, 0, w, h), image);
    CGContextRelease(ctx);
    size_t matches = 0;
    double scale = w / 240.0;
    size_t dx = lround(scale * 8);
    for (size_t y = h / 3; y < h * 4 / 5; ++y) {
        for (size_t x = w * 47 / 100; x < w / 2; ++x) {
            const uint8_t *white = rgb + (y * w + x) * 4;
            const uint8_t *green = white + 4 * dx;
            const uint8_t *black = white - 4 * dx;
            if (white[0] > 65 && white[1] > 65 && white[2] > 65 &&
                abs(white[0] - white[1]) < 35 && abs(white[1] - white[2]) < 35 &&
                green[1] > 65 && green[1] > green[0] + 45 && green[1] > green[2] + 45 &&
                black[0] < 35 && black[1] < 35 && black[2] < 35) ++matches;
        }
    }
    free(rgb);
    fprintf(stderr, "WindowServer capture %zux%zu: %zu black/white/green sprite samples\n", w, h, matches);
    return matches >= 16 * scale * scale;
}

static void probe(int attempt) {
    WindowImage capture = (WindowImage)dlsym(RTLD_DEFAULT, "CGWindowListCreateImage");
    if (!capture) { fprintf(stderr, "Window capture API unavailable\n"); _exit(76); }
    NSWindow *largest = nil;
    CGFloat maxArea = 0;
    for (NSWindow *w in NSApp.windows) {
        if (!w.visible || w.windowNumber <= 0 || ![w canBecomeMainWindow]) continue;
        CGFloat area = w.frame.size.width * w.frame.size.height;
        if (area > maxArea) { largest = w; maxArea = area; }
    }
    if (largest) {
        CGImageRef image = capture(CGRectNull, kCGWindowListOptionIncludingWindow,
            (CGWindowID)largest.windowNumber, kCGWindowImageBoundsIgnoreFraming | kCGWindowImageNominalResolution);
        if (image) {
            fprintf(stderr, "window=%d opacity=%.3f ", (int)largest.windowNumber, largest.alphaValue);
            BOOL match = hasSprite(image);
            if (!match && attempt == 7 && getenv("MGBA_TEST_PNG")) {
                NSBitmapImageRep *rep = [[NSBitmapImageRep alloc] initWithCGImage:image];
                [[rep representationUsingType:NSBitmapImageFileTypePNG properties:@{}]
                    writeToFile:[NSString stringWithUTF8String:getenv("MGBA_TEST_PNG")] atomically:YES];
            }
            CGImageRelease(image);
            if (match && fabs(largest.alphaValue - atof(getenv("MGBA_TEST_ALPHA"))) < .03) {
                fprintf(stderr, "Matched the public 2d-wrap test's displayed sprite.\n"); _exit(0);
            }
        } else {
            fprintf(stderr, "WindowServer returned no image for window %d\n", (int)largest.windowNumber);
        }
    } else {
        fprintf(stderr, "Waiting for visible game window\n");
    }
    if (attempt >= 7) _exit(75);
    dispatch_after(dispatch_time(DISPATCH_TIME_NOW, NSEC_PER_SEC), dispatch_get_main_queue(), ^{ probe(attempt + 1); });
}

__attribute__((constructor)) static void scheduleProbe(void) {
    if (!getenv("MGBA_TEST_ALPHA")) return;
    dispatch_after(dispatch_time(DISPATCH_TIME_NOW, 3 * NSEC_PER_SEC), dispatch_get_main_queue(), ^{ probe(1); });
}
