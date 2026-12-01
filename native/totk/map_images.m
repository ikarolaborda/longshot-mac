#import <Foundation/Foundation.h>
#import <CoreGraphics/CoreGraphics.h>
#import <ImageIO/ImageIO.h>

static CGImageRef readImage(NSString *path, int size) {
    CGImageSourceRef src = CGImageSourceCreateWithURL((__bridge CFURLRef)[NSURL fileURLWithPath:path], NULL);
    if (!src) return NULL;
    NSDictionary *options = @{(__bridge NSString *)kCGImageSourceCreateThumbnailFromImageAlways:@YES,
                              (__bridge NSString *)kCGImageSourceThumbnailMaxPixelSize:@(size)};
    CGImageRef image = CGImageSourceCreateThumbnailAtIndex(src, 0, (__bridge CFDictionaryRef)options);
    CFRelease(src);
    return image;
}

static BOOL writeImage(CGImageRef image, NSString *path) {
    CGImageDestinationRef dest = CGImageDestinationCreateWithURL((__bridge CFURLRef)[NSURL fileURLWithPath:path], CFSTR("public.png"), 1, NULL);
    if (!dest) return NO;
    CGImageDestinationAddImage(dest, image, NULL);
    BOOL ok = CGImageDestinationFinalize(dest);
    CFRelease(dest);
    return ok;
}

int main(int argc, char **argv) {
    @autoreleasepool {
        if (argc != 3) return 2;
        NSString *tiles = @(argv[1]), *output = @(argv[2]);
        CGColorSpaceRef rgb = CGColorSpaceCreateWithName(kCGColorSpaceSRGB);
        for (NSString *layer in @[@"Ground", @"Sky", @"Depths"]) {
            const int size = 300;
            CGContextRef ctx = CGBitmapContextCreate(NULL, 12 * size, 10 * size, 8, 0, rgb, (CGBitmapInfo)kCGImageAlphaPremultipliedLast);
            if (!ctx) return 1;
            for (int y = 0; y < 10; y++) for (int x = 0; x < 12; x++) {
                NSString *name = [NSString stringWithFormat:@"%@-%d-%d.astc", layer, x, y];
                CGImageRef tile = readImage([tiles stringByAppendingPathComponent:name], size);
                if (!tile) { NSLog(@"Could not decode %@", name); return 1; }
                CGContextDrawImage(ctx, CGRectMake(x * size, (9-y) * size, size, size), tile);
                CGImageRelease(tile);
            }
            CGImageRef world = CGBitmapContextCreateImage(ctx);
            BOOL ok = world && writeImage(world, [output stringByAppendingPathComponent:[layer stringByAppendingString:@".png"]]);
            if (world) CGImageRelease(world);
            CGContextRelease(ctx);
            if (!ok) return 1;
        }
        CGColorSpaceRelease(rgb);
        for (NSString *name in [NSFileManager.defaultManager contentsOfDirectoryAtPath:tiles error:NULL]) {
            if (![name hasPrefix:@"LargeDungeon"]) continue;
            CGImageRef floor = readImage([tiles stringByAppendingPathComponent:name], 1200);
            if (!floor) return 1;
            BOOL ok = writeImage(floor, [output stringByAppendingPathComponent:[name.stringByDeletingPathExtension stringByAppendingString:@".png"]]);
            CGImageRelease(floor);
            if (!ok) return 1;
        }
        return 0;
    }
}
