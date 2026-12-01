/* Included by the TotK 1.4.3 loader after rewriting and before it seals text.
   Each switch changes one byte of private data. No executable page changes during play. */
#include <stdatomic.h>
#include <libkern/OSCacheControl.h>
#include "longshot_table.inc"
#define LS_COUNT(a) (sizeof(a) / sizeof((a)[0]))
static _Atomic unsigned char *ls_flags;
unsigned longshot_cheat_count(void) { return LS_COUNT(ls_features); }
const char *longshot_cheat_name(unsigned i) {
    return i < LS_COUNT(ls_features) ? ls_features[i].name : NULL;
}
int longshot_cheat_on(unsigned i) {
    return ls_flags && i < LS_COUNT(ls_features) && atomic_load(&ls_flags[ls_features[i].id]);
}
void longshot_cheat_toggle(unsigned i) {
    if (!ls_flags || i >= LS_COUNT(ls_features)) return;
    unsigned id = ls_features[i].id;
    int enabled = !atomic_load(&ls_flags[id]);
    atomic_store(&ls_flags[id], enabled);
    char file[48];
    snprintf(file, sizeof file, "longshot-cheat-%u.txt", id);
    runtime_setting_save(file, enabled ? "1" : "0", "Longshot cheat");
}
static void longshot_install_cheats(Module *m) {
    if (m->file_size != LS_IMAGE_SIZE || sizeof(ls_words) > 0x4000)
        runtime_fail("Longshot cheat table differs from game image");
    uint8_t *page = m->base + m->size;
    for (size_t i = 0; i < LS_COUNT(ls_sites); ++i) {
        uint32_t original;
        if (ls_sites[i].offset + sizeof original > m->text_end)
            runtime_fail("Longshot cheat outside game text");
        memcpy(&original, m->base + ls_sites[i].offset, sizeof original);
        if (original != ls_sites[i].original)
            runtime_fail("Longshot cheat conflicts with another game patch");
    }
    memcpy(page, ls_words, sizeof ls_words);
    if (mprotect(page, 0x4000, PROT_READ | PROT_EXEC)) runtime_fail("seal Longshot cheat page");
    sys_icache_invalidate(page, sizeof ls_words);
    for (size_t i = 0; i < LS_COUNT(ls_sites); ++i)
        memcpy(m->base + ls_sites[i].offset, &ls_sites[i].branch, sizeof(uint32_t));
    ls_flags = (void *)(page - 0x4000 + LS_FIRST_FLAG);
    for (size_t i = 0; i < LS_COUNT(ls_features); ++i) {
        char file[48], value[16] = {0};
        unsigned id = ls_features[i].id;
        snprintf(file, sizeof file, "longshot-cheat-%u.txt", id);
        atomic_init(&ls_flags[id], runtime_setting_word(file, value, sizeof value) && (!strcmp(value, "1") || !strcmp(value, "1\n")));
    }
    fprintf(stderr, "[longshot] installed %zu TotK cheats at %zu checked sites\n",
            LS_COUNT(ls_features), LS_COUNT(ls_sites));
}

#include "longshot_jump.h"
#include "longshot_armory.h"
