/* Compile with clang -fobjc-arc -framework AppKit. Exercise the same package discovery and default launch paths as Finder. */
#define main longshot_desktop_main
#include "../../scripts/mac/title_picker.m"
#undef main
#include <assert.h>
#include <sys/stat.h>

static void file(NSString *path, NSData *bytes) {
    NSFileManager *fm = NSFileManager.defaultManager;
    assert([fm createDirectoryAtPath:path.stringByDeletingLastPathComponent withIntermediateDirectories:YES attributes:nil error:nil]);
    assert([bytes writeToFile:path atomically:YES]);
}

static NSBundle *bundle(NSString *path, NSString *identifier, NSString *exe) {
    NSDictionary *info = @{@"CFBundleIdentifier":identifier, @"CFBundleExecutable":exe, @"CFBundlePackageType":@"APPL",
                           @"CFBundleShortVersionString":@"1.4.3", @"LongshotDataDirectory":@"test"};
    NSError *error = nil;
    file([path stringByAppendingPathComponent:@"Contents/Info.plist"],
         [NSPropertyListSerialization dataWithPropertyList:info format:NSPropertyListXMLFormat_v1_0 options:0 error:&error]);
    NSString *binary = [path stringByAppendingPathComponent:[@"Contents/MacOS" stringByAppendingPathComponent:exe]];
    file(binary, [NSData dataWithBytes:"x" length:1]);
    assert(!chmod(binary.fileSystemRepresentation, 0700));
    return [NSBundle bundleWithPath:path];
}

int main(void) {
    @autoreleasepool {
        NSFileManager *fm = NSFileManager.defaultManager;
        NSString *root = [NSTemporaryDirectory() stringByAppendingPathComponent:NSUUID.UUID.UUIDString];
        NSBundle *app = bundle([root stringByAppendingPathComponent:@"Longshot.app"], ootID, @"longshot");
        NSData *bytes = [NSData dataWithBytes:"x" length:1];
        NSString *assets = [root stringByAppendingPathComponent:@"GameData/test"];
        NSString *ootImage = [assets stringByAppendingPathComponent:@"image.bin"];
        file([assets stringByAppendingPathComponent:@"romfs/test"], bytes);
        NSBundle *engine = bundle([root stringByAppendingPathComponent:@"TotK/Tears of the Kingdom.app"], totkID, @"TOTK");
        file([engine.bundlePath stringByAppendingPathComponent:@"Contents/Resources/totk/rewritten/v143/main.patched.bin"], bytes);
        NSString *totkImage = [root stringByAppendingPathComponent:@"TotK/GameData/v143/romfs.bin"];
        #define ACTION startAction(hasOcarina(app, root), tearsBundle(root) != nil)
        assert(ACTION == NoGame);
        file(ootImage, bytes); assert(ACTION == Ocarina);
        file(totkImage, bytes); assert(ACTION == Choose);
        file(ootImage, NSData.data); assert(ACTION == Tears);
        file(totkImage, NSData.data); assert(ACTION == NoGame);
        assert([fm removeItemAtPath:root error:nil]);
        puts("Passed empty, Ocarina only, Tears only, both games, and incomplete imports");
    }
}
