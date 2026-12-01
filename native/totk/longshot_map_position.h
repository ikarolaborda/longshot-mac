/* The map UI samples position at a game frame boundary. No game state is written. */
#include <pthread.h>
#include <time.h>
static _Atomic int ls_map_pending;
static pthread_mutex_t ls_map_lock = PTHREAD_MUTEX_INITIALIZER;
static float ls_map_xyz[3], ls_map_heading;
static int ls_map_layer = -1;
static uint64_t ls_sample_time;

int longshot_map_position(float xyz[3], float *heading) {
    pthread_mutex_lock(&ls_map_lock);
    memcpy(xyz, ls_map_xyz, sizeof ls_map_xyz);
    *heading = ls_map_heading;
    int layer = (clock_gettime_nsec_np(CLOCK_UPTIME_RAW) - ls_sample_time < 1500000000ull) ? ls_map_layer : -1;
    pthread_mutex_unlock(&ls_map_lock);
    atomic_store_explicit(&ls_map_pending, 1, memory_order_relaxed);
    return layer;
}

static void ls_sample_map(void) {
    if (!atomic_exchange_explicit(&ls_map_pending, 0, memory_order_relaxed)) return;
    uintptr_t main = (uintptr_t)runtime_module_base("main");
    uintptr_t player = runtime_player_pos_address();
    float xyz[3] = {0}, rot[9], heading = 0;
    int layer = -1;
    if (player && ls_pointer(main, 0x3ad66b0) && ls_pointer(ls_pointer(main, 0x3a83968), 0xb8) &&
        ls_read(player, 0, xyz, sizeof xyz) && ls_read(player, GAME_ACTOR_ROT - GAME_ACTOR_POS, rot, sizeof rot) &&
        isfinite(xyz[0]) && isfinite(xyz[1]) && isfinite(xyz[2]) && isfinite(rot[2]) && isfinite(rot[8]) &&
        (xyz[0] != 0 || xyz[2] != 0 || ls_in_gameplay(main))) {
        /* SeqQueryCalcMapLayer uses the environment's sky and cave boundaries at this location. */
        typedef int (*MapLayer)(const float *, int);
        layer = ((MapLayer)(main + LS_CALC_MAP_LAYER))(xyz, 1);
        heading = atan2f(rot[2], -rot[8]);
    }
    pthread_mutex_lock(&ls_map_lock);
    memcpy(ls_map_xyz, xyz, sizeof xyz);
    ls_map_heading = heading;
    ls_sample_time = clock_gettime_nsec_np(CLOCK_UPTIME_RAW);
    ls_map_layer = layer >= 0 && layer <= 2 ? layer : -1;
    pthread_mutex_unlock(&ls_map_lock);
}
