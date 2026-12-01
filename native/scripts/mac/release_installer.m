#import <AppKit/AppKit.h>
#import <mach-o/getsect.h>
#import <mach-o/ldsyms.h>

#ifndef LONGSHOT_RELEASE_TAG
#define LONGSHOT_RELEASE_TAG ""
#endif

static int execute(NSString *program, NSArray *args, NSURL *directory) {
    NSTask *task = [[NSTask alloc] init];
    task.executableURL = [NSURL fileURLWithPath:program];
    task.arguments = args;
    task.currentDirectoryURL = directory;
    NSError *error = nil;
    if (![task launchAndReturnError:&error]) {
        fprintf(stderr, "%s\n", error.localizedDescription.UTF8String);
        return 1;
    }
    [task waitUntilExit];
    return task.terminationStatus;
}

static NSString *chooseInput(NSString *message, BOOL directory) {
    NSOpenPanel *panel = [NSOpenPanel openPanel];
    panel.message = message;
    panel.allowsMultipleSelection = NO;
    panel.canChooseDirectories = directory;
    panel.canChooseFiles = !directory;
    return [panel runModal] == NSModalResponseOK ? panel.URL.path : nil;
}

static void installError(NSString *message, BOOL interactive) {
    fprintf(stderr, "%s\n", message.UTF8String);
    if (interactive) {
        NSAlert *notice = [NSAlert new];
        notice.messageText = @"Longshot installation did not finish";
        notice.informativeText = message;
        [notice runModal];
    }
}

int main(int argc, const char **argv) {
    @autoreleasepool {
        NSString *tag = @LONGSHOT_RELEASE_TAG;
        BOOL experimental = [tag containsString:@"-metal-experimental."];
        BOOL interactive = argc == 1;
        BOOL help = argc == 2 && !strcmp(argv[1], "--help");
        BOOL tears = !experimental && argc > 1 && !strcmp(argv[1], "--totk");
        if (help || (!interactive && (tears ? argc != 5 : argc != 2 || argv[1][0] == '-'))) {
            if (experimental)
                printf("Usage: Longshot-Experimental-Installer [previously-built-game-folder]\nInstall Longshot Experimental %s alongside Longshot, with a separate copy of your saves.\n", tag.UTF8String);
            else printf("Usage: Longshot-Mac-Installer [prepared-ocarina-folder]\n"
                        "       Longshot-Mac-Installer --totk BASE UPDATE PROD_KEYS\n"
                        "Install either game in Longshot %s. Open without arguments to choose a game.\n", tag.UTF8String);
            return help ? 0 : 2;
        }
        if (interactive) {
            [NSApplication sharedApplication];
            [NSApp setActivationPolicy:NSApplicationActivationPolicyRegular];
            [NSApp activateIgnoringOtherApps:YES];
            if (!experimental) {
                NSAlert *picker = [NSAlert new];
                picker.messageText = @"Which game would you like to install or update?";
                picker.informativeText = @"Both games open from Longshot in Applications.";
                [picker addButtonWithTitle:@"Ocarina of Time"];
                [picker addButtonWithTitle:@"Tears of the Kingdom"];
                [picker addButtonWithTitle:@"Cancel"];
                NSModalResponse result = [picker runModal];
                if (result != NSAlertFirstButtonReturn && result != NSAlertSecondButtonReturn) return 0;
                tears = result == NSAlertSecondButtonReturn;
            }
        }
        NSFileManager *fm = NSFileManager.defaultManager;
        NSArray *prompts = tears ? @[@"Choose your Tears of the Kingdom base game (.xci or .nsp).",
                                     @"Choose the Tears of the Kingdom 1.4.3 update (.nsp).",
                                     @"Choose the prod.keys file for your game."]
                                 : @[@"Choose your prepared Ocarina of Time game folder."];
        NSMutableArray<NSString *> *inputs = [NSMutableArray array];
        for (NSUInteger i = 0; i < prompts.count; i++) {
            NSString *input = interactive ? chooseInput(prompts[i], !tears) :
                [NSString stringWithUTF8String:argv[(tears ? 2 : 1) + i]];
            if (!input) return interactive ? 0 : 2;
            input = input.stringByStandardizingPath;
            if (!input.isAbsolutePath) input = [fm.currentDirectoryPath stringByAppendingPathComponent:input];
            BOOL directory = NO;
            if (![fm fileExistsAtPath:input isDirectory:&directory] || (tears ? directory : !directory) || ![fm isReadableFileAtPath:input]) {
                installError(prompts[i], interactive);
                return 2;
            }
            [inputs addObject:input];
        }
        if (!tears) {
            for (NSString *path in @[@".longshot_exefs/main", @"metal/build/shader-service/totk_xlate", @"metal/build/shader-service/oot_write_proof.dylib"]) {
                if (![fm fileExistsAtPath:[inputs[0] stringByAppendingPathComponent:path]]) {
                    installError([@"The selected Ocarina of Time folder is missing " stringByAppendingString:path], interactive);
                    return 2;
                }
            }
        }
        NSString *work = [NSTemporaryDirectory() stringByAppendingPathComponent:NSUUID.UUID.UUIDString];
        if (![fm createDirectoryAtPath:work withIntermediateDirectories:NO attributes:@{NSFilePosixPermissions:@0700} error:NULL]) return 1;
        NSURL *dir = [NSURL fileURLWithPath:work];
        unsigned long size = 0;
        const uint8_t *bytes = getsectiondata(&_mh_execute_header, "__DATA_CONST", "__builder", &size);
        NSString *archive = [work stringByAppendingPathComponent:@"source.tar.gz"];
        int rc = 1;
        if (bytes && size && [[NSData dataWithBytesNoCopy:(void *)bytes length:size freeWhenDone:NO] writeToFile:archive atomically:YES]) {
            rc = execute(@"/usr/bin/tar", @[@"-xzf", archive], dir);
            /* Finder launches with a system-only PATH, while the builder and its tools use Homebrew. */
            NSString *path = [NSString stringWithFormat:@"/opt/homebrew/bin:/usr/local/bin:%s", getenv("PATH") ?: "/usr/bin:/bin"];
            setenv("PATH", path.UTF8String, 1);
            if (!rc && tears) {
                NSString *python = @"python3";
                for (NSString *folder in [path componentsSeparatedByString:@":"]) {
                    if ([fm isExecutableFileAtPath:[folder stringByAppendingPathComponent:@"python3.14"]]) {
                        python = @"python3.14";
                        break;
                    }
                }
                NSMutableArray *args = [NSMutableArray arrayWithObjects:python, @"totk/install.py", nil];
                [args addObjectsFromArray:inputs];
                if (tag.length) [args addObjectsFromArray:@[@"--stable-release", tag]];
                rc = execute(@"/usr/bin/env", args, dir);
            } else if (!rc) {
                rc = execute(@"/usr/bin/env", @[@"python3", @"scripts/mac/install_game.py", inputs[0], tag], dir);
            }
        }
        [fm removeItemAtPath:work error:NULL];
        if (interactive) {
            NSAlert *notice = [[NSAlert alloc] init];
            notice.messageText = rc ? @"Longshot installation did not finish" : experimental ? @"Longshot Experimental is installed" : @"Longshot is installed in Applications";
            notice.informativeText = rc ? @"Run the installer from Terminal to see the build diagnostics. Use --help for the game arguments." : experimental ? @"Open Longshot Experimental from Applications." : @"Open Longshot from Applications.";
            [notice runModal];
        }
        return rc;
    }
}
