/* Included by TotK's AppKit view. A menu item and keypad 5 reach the same controls. */
extern unsigned longshot_cheat_count(void);
extern const char *longshot_cheat_name(unsigned i);
extern int longshot_cheat_on(unsigned i);
extern void longshot_cheat_toggle(unsigned i);

extern unsigned longshot_gear_count(void);
extern const char *longshot_gear_label(unsigned i);
extern int longshot_request_gear(unsigned index);

void longshot_gear_result(const char *message) {
    NSString *title = @(message);
    dispatch_async(dispatch_get_main_queue(), ^{
        if (!window || window.attachedSheet) return;
        NSAlert *alert = [NSAlert new];
        alert.messageText = title;
        [alert beginSheetModalForWindow:window completionHandler:nil];
    });
}

static void longshot_choose_equipment(void) {
    cheatMenuOpen = YES;
    runtime_input_clear_window();
    front_mouse_update();
    NSComboBox *gear = [[NSComboBox alloc] initWithFrame:NSMakeRect(0, 0, 400, 28)];
    gear.completes = YES;
    gear.numberOfVisibleItems = 12;
    for (unsigned i = 0; i < longshot_gear_count(); ++i) [gear addItemWithObjectValue:@(longshot_gear_label(i))];
    NSAlert *alert = [NSAlert new];
    alert.messageText = @"Choose equipment";
    alert.informativeText = @"Choose an item to place in front of Link, then pick it up in the game.";
    alert.accessoryView = gear;
    [alert addButtonWithTitle:@"Place item"];
    [alert addButtonWithTitle:@"Cancel"];
    alert.window.initialFirstResponder = gear;
    while ([alert runModal] == NSAlertFirstButtonReturn) {
        NSInteger index = [gear indexOfItemWithObjectValue:gear.stringValue];
        if (index >= 0) {
            if (!longshot_request_gear((unsigned)index)) longshot_gear_result("Another item is being placed. Try again.");
            break;
        }
        alert.informativeText = @"Select a matching item from the list.";
    }
    cheatMenuOpen = NO;
    runtime_input_clear_window();
    front_mouse_update();
}

@interface LongshotCheatActions : NSObject
-(void)toggle:(NSMenuItem *)item;
-(void)chooseGear:(id)sender;
@end

@implementation LongshotCheatActions
-(void)chooseGear:(id)sender {
    (void)sender;
    dispatch_async(dispatch_get_main_queue(), ^{ longshot_choose_equipment(); });
}
-(void)toggle:(NSMenuItem *)item {
    longshot_cheat_toggle((unsigned)item.tag);
}
@end

static void longshot_show_cheats(void) {
    if (!window || cheatMenuOpen || settingsOpen || textEntryOpen) return;
    cheatMenuOpen = YES;
    front_mouse_update();
    runtime_input_clear_window();
    NSMenu *menu = [[NSMenu alloc] initWithTitle:@"Longshot Cheats"];
    __attribute__((objc_precise_lifetime)) LongshotCheatActions *actions = [LongshotCheatActions new];
    menu.autoenablesItems = NO;
    for (unsigned i = 0; i < longshot_cheat_count(); ++i) {
        NSMenuItem *item = [menu addItemWithTitle:@(longshot_cheat_name(i))
                                          action:@selector(toggle:) keyEquivalent:@""];
        item.target = actions;
        item.tag = i;
        item.state = longshot_cheat_on(i) ? NSControlStateValueOn : NSControlStateValueOff;
    }
    [menu addItem:NSMenuItem.separatorItem];
    NSMenuItem *equipment = [menu addItemWithTitle:@"Choose equipment…" action:@selector(chooseGear:) keyEquivalent:@""];
    equipment.target = actions;
    NSView *view = window.contentView;
    [menu popUpMenuPositioningItem:nil atLocation:NSMakePoint(NSMidX(view.bounds), NSMidY(view.bounds)) inView:view];
    cheatMenuOpen = NO;
    front_mouse_update();
}
