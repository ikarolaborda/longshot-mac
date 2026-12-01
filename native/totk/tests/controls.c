/* Compile with -I pointing at the patched TotK runtime. Exercise the player's map, including a save/load round trip. */
#include "keyboard_map.h"
#include <assert.h>

int main(void) {
    KeyMap map, restored;
    char text[8192];
    const char *error = NULL;
    keymap_default(&map);
    assert(keymap_format(&map, text, sizeof text) > 0);
    assert(keymap_parse(text, &restored, &error) == 0);
    assert(!memcmp(&map, &restored, sizeof map));
    const int bindings[][2] = {{49,KEYMAP_X},{12,KEYMAP_L},{35,KEYMAP_R},{18,KEYMAP_ZL},{129,KEYMAP_ZL},
        {27,KEYMAP_ZR},{130,KEYMAP_ZR},{3,KEYMAP_Y},{128,KEYMAP_Y},{123,KEYMAP_DLEFT},{124,KEYMAP_DRIGHT},
        {125,KEYMAP_DDOWN},{126,KEYMAP_DUP}};
    for (size_t i = 0; i < sizeof bindings / sizeof *bindings; ++i) {
        unsigned char down[KEYMAP_INPUTS] = {0};
        down[bindings[i][0]] = 1;
        KeyMapOutput o = keymap_apply(&map, down, 1);
        assert(o.buttons == (1ull << bindings[i][1]));
        assert(!o.lx && !o.ly && !o.rx && !o.ry);
    }
    assert(!keymap_bindable(87) && !keymap_bindable(122));
    assert(keymap_action_of(&map, 35, NULL) != KEYMAP_SCREENSHOT);
    return 0;
}
