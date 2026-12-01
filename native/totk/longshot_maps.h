#import <ImageIO/ImageIO.h>

extern int longshot_map_position(float xyz[3], float *heading);
static NSString *lsCurrentLayer;
static NSPoint lsLocation;
static float lsDirection;

@interface LSMapView : NSView
@property BOOL miniature;
@property(nonatomic, copy) NSString *mapName;
@property(strong) NSImage *terrain;
@end

@implementation LSMapView
- (void)setMapName:(NSString *)name {
    if ([_mapName isEqualToString:name]) return;
    _mapName = [name copy];
    static NSCache<NSString *, NSImage *> *cache;
    static dispatch_queue_t loader;
    static dispatch_once_t once;
    dispatch_once(&once, ^{
        cache = [NSCache new];
        cache.totalCostLimit = 96 * 1024 * 1024;
        loader = dispatch_queue_create("dev.longshot.map-images", DISPATCH_QUEUE_SERIAL);
    });
    self.terrain = [cache objectForKey:name];
    self.needsDisplay = YES;
    if (self.terrain) return;
    NSURL *url = [NSBundle.mainBundle URLForResource:name withExtension:@"png" subdirectory:@"LongshotMaps"];
    if (!url) return;
    dispatch_async(loader, ^{
        NSImage *image = [cache objectForKey:name];
        if (!image) {
            CGImageSourceRef src = CGImageSourceCreateWithURL((__bridge CFURLRef)url, NULL);
            if (!src) return;
            NSDictionary *options = @{(__bridge NSString *)kCGImageSourceShouldCacheImmediately:@YES};
            CGImageRef cg = CGImageSourceCreateImageAtIndex(src, 0, (__bridge CFDictionaryRef)options);
            CFRelease(src);
            if (!cg) return;
            image = [[NSImage alloc] initWithCGImage:cg size:NSZeroSize];
            [cache setObject:image forKey:name cost:CGImageGetBytesPerRow(cg) * CGImageGetHeight(cg)];
            CGImageRelease(cg);
        }
        dispatch_async(dispatch_get_main_queue(), ^{
            if ([self.mapName isEqualToString:name]) {
                self.terrain = image;
                self.needsDisplay = YES;
            }
        });
    });
}

- (NSView *)hitTest:(NSPoint)point { return self.miniature ? nil : [super hitTest:point]; }

- (void)drawRect:(NSRect)dirty {
    (void)dirty;
    NSRect rect = self.bounds;
    [NSGraphicsContext saveGraphicsState];
    NSBezierPath *border = self.miniature ? [NSBezierPath bezierPathWithOvalInRect:NSInsetRect(rect, 2, 2)] :
                                            [NSBezierPath bezierPathWithRect:rect];
    [border addClip];
    [[NSColor colorWithCalibratedRed:0.065 green:0.11 blue:0.15 alpha:1] setFill];
    NSRectFill(rect);
    NSImage *image = self.terrain;
    NSPoint pin = NSMakePoint(NSMidX(rect), NSMidY(rect));
    if (image) {
        NSSize size = image.size;
        NSRect src = NSMakeRect(0, 0, size.width, size.height);
        NSRect dst = rect;
        if (self.miniature) {
            CGFloat side = size.width * (600.0 / 12000.0);
            src = NSMakeRect(lsLocation.x * size.width - side/2, lsLocation.y * size.height - side/2, side, side);
        } else {
            CGFloat scale = MIN(NSWidth(rect)/size.width, NSHeight(rect)/size.height);
            dst.size = NSMakeSize(size.width * scale, size.height * scale);
            dst.origin = NSMakePoint(NSMidX(rect)-dst.size.width/2, NSMidY(rect)-dst.size.height/2);
            pin = NSMakePoint(NSMinX(dst)+lsLocation.x*NSWidth(dst), NSMinY(dst)+lsLocation.y*NSHeight(dst));
        }
        [image drawInRect:dst fromRect:src operation:NSCompositingOperationSourceOver fraction:1];
        if ([self.mapName isEqualToString:lsCurrentLayer]) {
            [NSGraphicsContext saveGraphicsState];
            NSAffineTransform *transform = [NSAffineTransform transform];
            [transform translateXBy:pin.x yBy:pin.y];
            [transform rotateByRadians:-lsDirection];
            [transform concat];
            NSBezierPath *arrow = [NSBezierPath bezierPath];
            [arrow moveToPoint:NSMakePoint(0,8)];
            [arrow lineToPoint:NSMakePoint(-6,-6)];
            [arrow lineToPoint:NSMakePoint(0,-3)];
            [arrow lineToPoint:NSMakePoint(6,-6)];
            [arrow closePath];
            [NSColor.blackColor setStroke]; arrow.lineWidth=3; [arrow stroke];
            [NSColor.systemYellowColor setFill]; [arrow fill];
            [NSGraphicsContext restoreGraphicsState];
        }
    }
    if (self.miniature) {
        NSDictionary *style = @{NSFontAttributeName:[NSFont boldSystemFontOfSize:11],
                                NSForegroundColorAttributeName:NSColor.whiteColor,
                                NSBackgroundColorAttributeName:[NSColor.blackColor colorWithAlphaComponent:0.65]};
        [@" N " drawAtPoint:NSMakePoint(NSMidX(rect)-7, NSMaxY(rect)-19) withAttributes:style];
        [NSColor.lightGrayColor setStroke]; border.lineWidth=3; [border stroke];
    }
    [NSGraphicsContext restoreGraphicsState];
}
@end

@interface LSMapController : NSObject
@property(strong) LSMapView *mini, *atlas;
@property(strong) NSPopUpButton *layers;
@property(strong) NSScrollView *scroll;
@property(strong) NSPanel *panel;
@property(strong) NSMenuItem *toggle;
@property BOOL enabled;
@end

@implementation LSMapController
- (void)tick {
    if (!self.enabled && !lsMapOpen) return;
    float xyz[3], heading;
    int layer = longshot_map_position(xyz, &heading);
    NSString *name = (layer >= 0 && layer < 3) ? @[@"Sky", @"Ground", @"Depths"][layer] : nil;
    self.mini.hidden = !self.enabled || !name || lsMapOpen;
    NSPoint position = NSMakePoint((xyz[0]+6000.0)/12000.0, (5000.0-xyz[2])/10000.0);
    if (name == lsCurrentLayer && NSEqualPoints(lsLocation, position) && lsDirection == heading) return;
    lsCurrentLayer = name; lsLocation = position; lsDirection = heading;
    if (name) {
        self.mini.mapName = name;
        self.mini.accessibilityValue = [NSString stringWithFormat:@"%@, %.0f, %.0f", name, xyz[0], -xyz[2]];
    }
    self.mini.needsDisplay = YES;
    self.atlas.needsDisplay = YES;
}
- (void)installMini {
    CGFloat diameter = 138;
    self.mini = [[LSMapView alloc] initWithFrame:NSMakeRect(NSWidth(window.contentView.bounds)-diameter-16, 16, diameter, diameter)];
    self.mini.autoresizingMask = NSViewMinXMargin | NSViewMaxYMargin;
    self.mini.miniature = YES;
    self.mini.hidden = YES;
    [self.mini setAccessibilityElement:YES];
    self.mini.accessibilityRole = NSAccessibilityImageRole;
    self.mini.accessibilityLabel = @"Longshot minimap";
    [window.contentView addSubview:self.mini positioned:NSWindowBelow relativeTo:bootOverlay];
    [NSTimer scheduledTimerWithTimeInterval:0.25 repeats:YES block:^(NSTimer *timer){ (void)timer; [self tick]; }];
}
- (void)toggleMini:(id)sender {
    (void)sender;
    self.enabled = !self.enabled;
    runtime_setting_save("longshot-minimap.txt", self.enabled ? "on" : "off", "Longshot minimap");
    self.toggle.state = self.enabled ? NSControlStateValueOn : NSControlStateValueOff;
    self.mini.hidden = !self.enabled || !lsCurrentLayer;
    [self tick];
}
- (void)chooseLayer:(id)sender {
    (void)sender;
    self.atlas.mapName = self.layers.selectedItem.representedObject;
    self.atlas.accessibilityLabel = self.layers.titleOfSelectedItem;
    self.scroll.magnification = 1;
}
- (void)zoom:(NSButton *)button {
    self.scroll.magnification = MAX(1, MIN(5, self.scroll.magnification * (button.tag > 0 ? 1.5 : 1/1.5)));
}
- (void)close:(id)sender { (void)sender; [window endSheet:self.panel]; }
- (void)open:(id)sender {
    (void)sender;
    if (!window || window.attachedSheet || settingsOpen || cheatMenuOpen || textEntryOpen) return;
    lsMapOpen = YES;
    [self tick];
    runtime_input_clear_window();
    front_mouse_update();
    CGFloat width = MAX(350, MIN(880, NSWidth(window.contentView.bounds)-28));
    CGFloat height = MAX(200, MIN(690, NSHeight(window.contentView.bounds)-50));
    self.panel = [[NSPanel alloc] initWithContentRect:NSMakeRect(0,0,width,height) styleMask:NSWindowStyleMaskTitled
                                               backing:NSBackingStoreBuffered defer:NO];
    self.panel.title = @"World Maps";
    NSView *body = self.panel.contentView;
    self.layers = [[NSPopUpButton alloc] initWithFrame:NSMakeRect(15,height-41,width-215,27) pullsDown:NO];
    self.layers.accessibilityLabel = @"Map layer or dungeon floor";
    self.layers.target=self; self.layers.action=@selector(chooseLayer:);
    for (NSString *key in @[@"Sky", @"Ground", @"Depths"]) {
        [self.layers addItemWithTitle:[key isEqual:@"Ground"] ? @"Surface" : key];
        self.layers.lastItem.representedObject=key;
    }
    if (lsCurrentLayer) [self.layers selectItemAtIndex:[self.layers indexOfItemWithRepresentedObject:lsCurrentLayer]];
    else [self.layers selectItemAtIndex:1];
    NSDictionary *dungeons = @{@"Electric":@"Lightning Temple", @"Fire":@"Fire Temple", @"Wind":@"Wind Temple",
                               @"Water":@"Water Temple", @"HyruleCastle":@"Hyrule Castle"};
    NSArray<NSURL *> *urls = [NSBundle.mainBundle URLsForResourcesWithExtension:@"png" subdirectory:@"LongshotMaps"];
    for (NSURL *url in [urls sortedArrayUsingComparator:^NSComparisonResult(NSURL *a, NSURL *b) {
        return [a.lastPathComponent localizedStandardCompare:b.lastPathComponent];
    }]) {
        NSString *key = url.lastPathComponent.stringByDeletingPathExtension;
        if (![key hasPrefix:@"LargeDungeon"]) continue;
        NSArray *parts = [[key substringFromIndex:@"LargeDungeon".length] componentsSeparatedByString:@"_"];
        if (parts.count != 2 || !dungeons[parts[0]]) continue;
        [self.layers addItemWithTitle:[NSString stringWithFormat:@"%@ · %@", dungeons[parts[0]], parts[1]]];
        self.layers.lastItem.representedObject=key;
    }
    [body addSubview:self.layers];
    for (int i=0; i<3; i++) {
        NSButton *btn=[NSButton buttonWithTitle:@[@"−", @"+", @"Done"][i] target:self action:i==2 ? @selector(close:) : @selector(zoom:)];
        btn.frame=NSMakeRect(width-195+i*52,height-41,i==2 ? 80 : 48,28);
        btn.tag=i==0 ? -1 : 1;
        if (i==2) btn.keyEquivalent=@"\033";
        else btn.accessibilityLabel=i==0 ? @"Zoom out" : @"Zoom in";
        [body addSubview:btn];
    }
    self.scroll=[[NSScrollView alloc] initWithFrame:NSMakeRect(0,0,width,height-51)];
    self.scroll.hasVerticalScroller=YES; self.scroll.hasHorizontalScroller=YES;
    self.scroll.scrollerStyle=NSScrollerStyleOverlay;
    self.scroll.allowsMagnification=YES; self.scroll.minMagnification=1; self.scroll.maxMagnification=5;
    self.atlas=[[LSMapView alloc] initWithFrame:self.scroll.contentView.bounds];
    [self.atlas setAccessibilityElement:YES]; self.atlas.accessibilityRole=NSAccessibilityImageRole;
    self.scroll.documentView=self.atlas;
    [body addSubview:self.scroll];
    [self chooseLayer:nil];
    [window beginSheet:self.panel completionHandler:^(NSModalResponse result) {
        (void)result;
        self.panel=nil; self.layers=nil; self.scroll=nil; self.atlas=nil;
        lsMapOpen=NO;
        runtime_input_clear_window();
        [window makeFirstResponder:window.contentView];
        front_mouse_update();
        [self tick];
    }];
}
@end

static LSMapController *lsMaps;
static void ls_add_map_menu(NSMenu *view) {
    lsMaps=[LSMapController new];
    char word[16];
    lsMaps.enabled=!(runtime_setting_word("longshot-minimap.txt",word,sizeof word) && !strncmp(word,"off",3));
    [view addItem:NSMenuItem.separatorItem];
    NSMenuItem *open=[view addItemWithTitle:@"World Maps…" action:@selector(open:) keyEquivalent:@""];
    open.target=lsMaps;
    lsMaps.toggle=[view addItemWithTitle:@"Always Show Minimap" action:@selector(toggleMini:) keyEquivalent:@""];
    lsMaps.toggle.target=lsMaps;
    lsMaps.toggle.state=lsMaps.enabled ? NSControlStateValueOn : NSControlStateValueOff;
}
static BOOL ls_map_key(NSEvent *e) {
    if (e.keyCode!=46 || settingsOpen || e.modifierFlags & (NSEventModifierFlagOption|NSEventModifierFlagControl|NSEventModifierFlagShift)) return NO;
    KeyMap map; extern void runtime_keymap_get(KeyMap *);
    runtime_keymap_get(&map);
    if (keymap_action_of(&map,46,NULL)!=KEYMAP_MINUS) return NO;
    if (!e.isARepeat) [lsMaps open:nil];
    return YES;
}
