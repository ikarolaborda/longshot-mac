#import <AppKit/AppKit.h>
#include <stdio.h>
#include <unistd.h>
#include <sys/stat.h>

static NSString *const ootID = @"dev.longshot.game";
static NSString *const totkID = @"dev.longshot.game.totk";

static BOOL readableFile(NSString *path) {
    struct stat item;
    return path.length && !stat(path.fileSystemRepresentation, &item) && S_ISREG(item.st_mode) && item.st_size > 0 &&
           !access(path.fileSystemRepresentation, R_OK);
}

static BOOL hasOcarina(NSBundle *bundle, NSString *support) {
    NSString *data = [bundle objectForInfoDictionaryKey:@"LongshotDataDirectory"];
    NSString *assets = data.length ? [[support stringByAppendingPathComponent:@"GameData"] stringByAppendingPathComponent:data]
                                   : [bundle.resourcePath stringByAppendingPathComponent:@"Game"];
    BOOL isDirectory = NO;
    return [NSFileManager.defaultManager isExecutableFileAtPath:[bundle.bundlePath stringByAppendingPathComponent:@"Contents/MacOS/longshot"]] &&
           readableFile([assets stringByAppendingPathComponent:@"image.bin"]) &&
           [NSFileManager.defaultManager fileExistsAtPath:[assets stringByAppendingPathComponent:@"romfs"] isDirectory:&isDirectory] && isDirectory;
}

static NSBundle *tearsBundle(NSString *support) {
    NSString *folder = [support stringByAppendingPathComponent:@"TotK"];
    NSBundle *game = [NSBundle bundleWithPath:[folder stringByAppendingPathComponent:@"Tears of the Kingdom.app"]];
    if (![game.bundleIdentifier isEqual:totkID] || ![[game objectForInfoDictionaryKey:@"CFBundleShortVersionString"] isEqual:@"1.4.3"] || ![NSFileManager.defaultManager isExecutableFileAtPath:game.executablePath])
        return nil;
    NSString *data = [game objectForInfoDictionaryKey:@"MNGGameDataFolder"] ?: [folder stringByAppendingPathComponent:@"GameData"];
    NSString *image = [data stringByAppendingPathComponent:@"v143/romfs.bin"];
    if (!readableFile(image) || !readableFile([game.resourcePath stringByAppendingPathComponent:@"totk/rewritten/v143/main.patched.bin"])) return nil;
    return game;
}

typedef enum { NoGame, Ocarina, Tears, Choose } StartAction;
static StartAction startAction(BOOL oot, BOOL totk) {
    if (oot && totk) return Choose;
    if (oot) return Ocarina;
    return totk ? Tears : NoGame;
}

static void activatePicker(void) {
    [NSApplication sharedApplication];
    [NSApp setActivationPolicy:NSApplicationActivationPolicyRegular];
    if (!NSApp.isRunning) [NSApp finishLaunching];
    [NSApp activateIgnoringOtherApps:YES];
}

static void showError(NSString *summary, NSString *detail) {
    activatePicker();
    NSAlert *alert = [NSAlert new];
    alert.messageText = summary;
    alert.informativeText = detail;
    [alert runModal];
}

static int openTears(NSBundle *game) {
    [NSApplication sharedApplication];
    __block BOOL done = NO, success = NO;
    [NSWorkspace.sharedWorkspace openApplicationAtURL:game.bundleURL configuration:[NSWorkspaceOpenConfiguration configuration]
        completionHandler:^(NSRunningApplication *app, NSError *error) {
            dispatch_async(dispatch_get_main_queue(), ^{
                success = app != nil;
                if (error) showError(@"Tears of the Kingdom could not open", error.localizedDescription);
                done = YES;
            });
        }];
    while (!done) [NSRunLoop.currentRunLoop runUntilDate:[NSDate dateWithTimeIntervalSinceNow:.05]];
    return success ? 0 : 1;
}

int main(int argc, char **argv) {
    @autoreleasepool {
        NSBundle *bundle = NSBundle.mainBundle;
        if (![bundle.bundleIdentifier isEqual:ootID]) return 2;
        NSString *support = [NSHomeDirectory() stringByAppendingPathComponent:@"Library/Application Support/Longshot"];
        BOOL oot = hasOcarina(bundle, support);
        NSBundle *totk = tearsBundle(support);
        const char *arg = argc > 1 ? argv[1] : "";
        if (!strcmp(arg, "--list-games")) {
            if (oot) puts("oot");
            if (totk) puts("totk");
            return 0;
        }
        BOOL explicitOOT = !strcmp(arg, "--oot"), explicitTotK = !strcmp(arg, "--totk");
        BOOL legacy = argc > 1 && !explicitOOT && !explicitTotK && strncmp(arg, "-psn_", 5);
        StartAction action = startAction(oot, totk != nil);
        BOOL chooseOOT = explicitOOT || legacy || action == Ocarina;
        if (!legacy && ((action == NoGame) || (explicitOOT && !oot) || (explicitTotK && !totk))) {
            showError(@"Game data is missing", @"Import the base game and its supported update, then open Longshot again.");
            return 1;
        }
        if (!legacy && !explicitOOT && !explicitTotK && action == Choose) {
            activatePicker();
            NSAlert *picker = [NSAlert new];
            picker.messageText = @"Choose a game";
            [picker addButtonWithTitle:@"Ocarina of Time"];
            [picker addButtonWithTitle:@"Tears of the Kingdom"];
            [picker addButtonWithTitle:@"Cancel"];
            NSModalResponse response = [picker runModal];
            if (response != NSAlertFirstButtonReturn && response != NSAlertSecondButtonReturn) return 0;
            chooseOOT = response == NSAlertFirstButtonReturn;
        }
        if (!chooseOOT) return openTears(totk);
        NSString *exe = [bundle.bundlePath stringByAppendingPathComponent:@"Contents/MacOS/longshot"];
        char **args = explicitOOT ? argv + 1 : argv;
        args[0] = (char *)exe.fileSystemRepresentation;
        execv(args[0], args);
        perror("launch Ocarina of Time");
        return 1;
    }
}
