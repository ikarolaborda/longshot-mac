/* TotK 1.4.3. Apply one vertical impulse per additional jump press at the game's frame-end fence. */
#include <math.h>

_Atomic int longshot_jump_requested;
static int ls_jump_held; /* accessed only while the pad sampler owns inputLock */

void longshot_sample_jump(uint64_t buttons) {
    int down = !!(buttons & (1u << 2)); /* logical Switch X after keyboard, mouse and controller mapping */
    if (down && !ls_jump_held && ls_flags && atomic_load_explicit(&ls_flags[17], memory_order_relaxed))
        atomic_store(&longshot_jump_requested, 1);
    ls_jump_held = down;
}

static int ls_read(uintptr_t base, size_t offset, void *out, size_t size) {
    mach_vm_size_t got = 0;
    if (!base || base > UINTPTR_MAX - offset || base + offset > UINTPTR_MAX - size) return 0;
    return mach_vm_read_overwrite(mach_task_self(), base + offset, size, (uintptr_t)out, &got) == KERN_SUCCESS && got == size;
}

static uintptr_t ls_pointer(uintptr_t base, size_t offset) {
    uintptr_t value = 0;
    if (!ls_read(base, offset, &value, sizeof value) || (value & 7)) return 0;
    return value;
}

static int ls_in_gameplay(uintptr_t main) {
    uintptr_t pouch = ls_pointer(main, 0x3a81678), events = ls_pointer(main, 0x3ada558);
    uintptr_t player_state = ls_pointer(main, 0x3a82e70);
    uintptr_t event = 0;
    uint8_t menu = 1, player_flags = 0;
    if (!ls_read(pouch, 0x1fcc0, &menu, sizeof menu) || menu ||
        !ls_read(events, 0x58, &event, sizeof event) || event ||
        !ls_read(player_state, 0x658, &player_flags, sizeof player_flags) || !(player_flags & 1)) return 0;
    return 1;
}

void longshot_frame_jump(void) {
    if (!atomic_exchange(&longshot_jump_requested, 0) || !atomic_load(&ls_flags[17])) return;
    uintptr_t main = (uintptr_t)runtime_module_base("main");
    if (!ls_in_gameplay(main)) return;

    /* A stale or incomplete physics component is normal at scene boundaries. The native read must succeed at every step. */
    static const size_t path[] = {0x3ad99b8, 0x70, 0x40, 0xd0, 0xc0, 0x198, 0x38};
    uintptr_t physics = main;
    for (size_t i = 0; i < sizeof path / sizeof *path; ++i) {
        physics = ls_pointer(physics, path[i]);
        if (!physics) return;
    }
    float old_velocity;
    if (!ls_read(physics, 0xf4, &old_velocity, sizeof old_velocity) ||
        !isfinite(old_velocity) || fabsf(old_velocity) < 0.02f || fabsf(old_velocity) > 160.0f) return;
    float impulse = 10.0f;
    kern_return_t result = mach_vm_write(mach_task_self(), physics + 0xf4, (vm_offset_t)&impulse, sizeof impulse);
    if (result == KERN_SUCCESS && getenv("TOTK_SURVEY"))
        fprintf(stderr, "[longshot] air jump: vertical speed %.2f -> %.2f\n", old_velocity, impulse);
}
