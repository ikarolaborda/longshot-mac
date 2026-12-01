/* Each request creates a normal pickup in front of Link, on the game thread. */
#include "world_survey.h"
#include <stddef.h>

static _Atomic unsigned ls_drop;
static _Atomic int ls_drop_pending;
unsigned longshot_gear_count(void) { return LS_COUNT(ls_gear); }
const char *longshot_gear_label(unsigned i) { return i < LS_COUNT(ls_gear) ? ls_gear[i].label : NULL; }
int longshot_request_gear(unsigned index) {
    unsigned empty = 0;
    if (index >= LS_COUNT(ls_gear) || !atomic_compare_exchange_strong(&ls_drop, &empty, index + 1)) return 0;
    atomic_store(&ls_drop_pending, 1);
    return 1;
}

int longshot_test_gear(const char *actor) {
    const char *test = getenv("TOTK_SURVEY"), *owner = getenv("TOTK_SLOT_OWNER");
    if (!test || strcmp(test, "1") || !owner || !strcmp(owner, "user")) return 0;
    for (unsigned i = 0; i < LS_COUNT(ls_gear); ++i)
        if (!strcmp(actor, ls_gear[i].actor)) return longshot_request_gear(i);
    return 0;
}

typedef struct {
    float at[3], rotation[9], scale[3];
    uint32_t padding;
    const char *label;
    uint8_t reserved[16];
    void *blackboard, *extra[6];
    uint8_t transform, tail[7];
} LongshotActorArgs;
typedef struct { int32_t capacity, pad; void *data; int32_t count, pad2; uint8_t entries[32][0xc8]; } LongshotActorBoard;
_Static_assert(sizeof(LongshotActorArgs) == 0x98 && offsetof(LongshotActorArgs, blackboard) == 0x58 &&
               offsetof(LongshotActorArgs, transform) == 0x90 && sizeof(LongshotActorBoard) == 0x1918, "1.4.3 creation ABI");
extern void longshot_gear_result(const char *message);
static void ls_drop_equipment(void) {
    unsigned index = atomic_exchange(&ls_drop, 0);
    if (!index || index > LS_COUNT(ls_gear)) return;
    uintptr_t main = (uintptr_t)runtime_module_base("main");
    uintptr_t manager = ls_pointer(main, 0x3ad7450);
    uintptr_t position = runtime_player_pos_address();
    float xyz[3], rot[9];
    if (!manager || !position || !ls_in_gameplay(main) || !ls_read(position, 0, xyz, sizeof xyz) ||
        !ls_read(position, GAME_ACTOR_ROT - GAME_ACTOR_POS, rot, sizeof rot)) {
        longshot_gear_result("Return to gameplay and choose the item again.");
        return;
    }
    const float len = hypotf(rot[2], rot[8]);
    if (!isfinite(len) || len < 0.001f || !isfinite(xyz[0]) || !isfinite(xyz[1]) || !isfinite(xyz[2])) {
        longshot_gear_result("Wait until Link is standing in the world and try again.");
        return;
    }
    LongshotActorBoard board = {.capacity = 32}; board.data = board.entries;
    LongshotActorArgs args = {.label = "", .blackboard = &board, .transform = 7, .scale = {1,1,1}};
    args.rotation[0] = args.rotation[4] = args.rotation[8] = 1;
    args.at[0] = xyz[0] + 1.6f * rot[2] / len; args.at[1] = xyz[1] + 0.5f; args.at[2] = xyz[2] + 1.6f * rot[8] / len;
    typedef uint32_t (*CreateActor)(uintptr_t, const char **, LongshotActorArgs *, void *, uint64_t, void *, void *, void *,
                                    uint64_t, uint32_t *, uintptr_t *);
    const char *name = ls_gear[index - 1].actor;
    uintptr_t created = 0; uint32_t result = 0;
    uint32_t accepted = ((CreateActor)(main + LS_REQUEST_CREATE))(manager, &name, &args, NULL, 1, NULL, NULL, NULL,
                                                                0, &result, &created);
    if (!(accepted & 1)) longshot_gear_result("The game could not place the item here.");
    if (getenv("TOTK_SURVEY")) fprintf(stderr, "[longshot] equipment %s requested=%u result=%u actor=%d\n",
                                      name, accepted & 1, result, created != 0);
}

#include "longshot_map_position.h"

int longshot_frame_work_pending(void) {
    return atomic_load_explicit(&longshot_jump_requested, memory_order_relaxed) ||
           atomic_load_explicit(&ls_drop_pending, memory_order_relaxed) ||
           atomic_load_explicit(&ls_map_pending, memory_order_relaxed);
}

void longshot_frame_work(void) {
    ls_sample_map();
    if (atomic_exchange(&ls_drop_pending, 0)) ls_drop_equipment();
    if (atomic_load(&longshot_jump_requested)) longshot_frame_jump();
}
