// wlvsync: vblank clock for the a3i lab, taken from the compositor.
//
// apple-drm does not implement DRM_IOCTL_WAIT_VBLANK (EOPNOTSUPP), so the only
// unprivileged source of display timing is wp_presentation feedback. This maps a
// small window, recommits it every frame, and publishes the timestamp and period
// of the latest presentation.
// With -DWLV_TRACE: print one row per presentation until EOF on stdin.
#define _GNU_SOURCE
#include "wlvsync.h"

#include <pthread.h>
#include <stdatomic.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <time.h>
#include <unistd.h>
#include <wayland-client.h>

#include "presentation-time-client-protocol.h"
#include "xdg-shell-client-protocol.h"

enum { W = 96, H = 96 };

static struct wl_display *display;
static struct wl_compositor *compositor;
static struct wl_shm *shm;
static struct xdg_wm_base *wm_base;
static struct wp_presentation *presentation;
static struct wl_surface *surface;
static struct wl_buffer *buffer;
static _Atomic uint64_t g_last_ns, g_refresh_ns, g_frames;
static _Atomic int g_clock = -1;

static void draw(void);

static void fb_sync_output(void *d, struct wp_presentation_feedback *fb, struct wl_output *o) {
    (void)d; (void)fb; (void)o;
}
static void fb_presented(void *d, struct wp_presentation_feedback *fb, uint32_t sec_hi, uint32_t sec_lo,
                         uint32_t nsec, uint32_t refresh, uint32_t seq_hi, uint32_t seq_lo, uint32_t flags) {
    (void)d; (void)seq_hi; (void)seq_lo; (void)flags;
    atomic_store(&g_last_ns, (((uint64_t)sec_hi << 32) | sec_lo) * 1000000000ull + nsec);
    if (refresh) atomic_store(&g_refresh_ns, refresh);
    atomic_fetch_add(&g_frames, 1);
#ifdef WLV_TRACE
    printf("%llu %u %llu %u\n", (unsigned long long)atomic_load(&g_last_ns), refresh,
           ((unsigned long long)seq_hi << 32) | seq_lo, flags);
#endif
    wp_presentation_feedback_destroy(fb);
}
static void fb_discarded(void *d, struct wp_presentation_feedback *fb) {
    (void)d;
    wp_presentation_feedback_destroy(fb);
}
static const struct wp_presentation_feedback_listener fb_listener = {fb_sync_output, fb_presented, fb_discarded};

static void frame_done(void *d, struct wl_callback *cb, uint32_t t) {
    (void)d; (void)t;
    wl_callback_destroy(cb);
    draw();
}
static const struct wl_callback_listener frame_listener = {frame_done};

static void draw(void) {
    wl_callback_add_listener(wl_surface_frame(surface), &frame_listener, NULL);
    wp_presentation_feedback_add_listener(wp_presentation_feedback(presentation, surface), &fb_listener, NULL);
    wl_surface_attach(surface, buffer, 0, 0);
    wl_surface_damage(surface, 0, 0, W, H);
    wl_surface_commit(surface);
}

static void pres_clock(void *d, struct wp_presentation *p, uint32_t clk) {
    (void)d; (void)p;
    atomic_store(&g_clock, (int)clk);
}
static const struct wp_presentation_listener pres_listener = {pres_clock};

static void wm_ping(void *d, struct xdg_wm_base *b, uint32_t serial) {
    (void)d;
    xdg_wm_base_pong(b, serial);
}
static const struct xdg_wm_base_listener wm_listener = {wm_ping};

static void xs_configure(void *d, struct xdg_surface *xs, uint32_t serial) {
    int *configured = d;
    xdg_surface_ack_configure(xs, serial);
    if (!*configured) {
        *configured = 1;
        draw();
    }
}
static const struct xdg_surface_listener xs_listener = {xs_configure};

static void tl_configure(void *d, struct xdg_toplevel *t, int32_t w, int32_t h, struct wl_array *s) {
    (void)d; (void)t; (void)w; (void)h; (void)s;
}
static void tl_close(void *d, struct xdg_toplevel *t) { (void)d; (void)t; }
static const struct xdg_toplevel_listener tl_listener = {tl_configure, tl_close};

static void reg_global(void *d, struct wl_registry *r, uint32_t name, const char *iface, uint32_t ver) {
    (void)d; (void)ver;
    if (!strcmp(iface, wl_compositor_interface.name))
        compositor = wl_registry_bind(r, name, &wl_compositor_interface, 4);
    else if (!strcmp(iface, wl_shm_interface.name))
        shm = wl_registry_bind(r, name, &wl_shm_interface, 1);
    else if (!strcmp(iface, xdg_wm_base_interface.name))
        wm_base = wl_registry_bind(r, name, &xdg_wm_base_interface, 1);
    else if (!strcmp(iface, wp_presentation_interface.name))
        presentation = wl_registry_bind(r, name, &wp_presentation_interface, 1);
}
static void reg_remove(void *d, struct wl_registry *r, uint32_t name) { (void)d; (void)r; (void)name; }
static const struct wl_registry_listener reg_listener = {reg_global, reg_remove};

static void *loop(void *arg) {
    (void)arg;
    while (wl_display_dispatch(display) != -1) {}
    return NULL;
}

int wlv_start(void) {
    static int configured;
    display = wl_display_connect(NULL);
    if (!display) { fprintf(stderr, "wlvsync: no Wayland display\n"); return -1; }
    struct wl_registry *reg = wl_display_get_registry(display);
    wl_registry_add_listener(reg, &reg_listener, NULL);
    wl_display_roundtrip(display);
    if (!compositor || !shm || !wm_base || !presentation) {
        fprintf(stderr, "wlvsync: compositor lacks a required global\n");
        return -1;
    }
    wp_presentation_add_listener(presentation, &pres_listener, NULL);
    xdg_wm_base_add_listener(wm_base, &wm_listener, NULL);

    int fd = memfd_create("a3i-vsync", MFD_CLOEXEC);
    size_t size = W * H * 4;
    if (fd < 0 || ftruncate(fd, (off_t)size) < 0) { perror("wlvsync: memfd"); return -1; }
    void *px = mmap(NULL, size, PROT_READ | PROT_WRITE, MAP_SHARED, fd, 0);
    if (px == MAP_FAILED) { perror("wlvsync: mmap"); return -1; }
    memset(px, 0x40, size);
    struct wl_shm_pool *pool = wl_shm_create_pool(shm, fd, (int32_t)size);
    buffer = wl_shm_pool_create_buffer(pool, 0, W, H, W * 4, WL_SHM_FORMAT_XRGB8888);

    surface = wl_compositor_create_surface(compositor);
    struct xdg_surface *xs = xdg_wm_base_get_xdg_surface(wm_base, surface);
    xdg_surface_add_listener(xs, &xs_listener, &configured);
    struct xdg_toplevel *tl = xdg_surface_get_toplevel(xs);
    xdg_toplevel_add_listener(tl, &tl_listener, NULL);
    xdg_toplevel_set_title(tl, "a3i vsync source");
    wl_surface_commit(surface);

    pthread_t th;
    pthread_create(&th, NULL, loop, NULL);
    for (int i = 0; i < 300 && atomic_load(&g_frames) < 30; i++) usleep(10000);
    if (atomic_load(&g_frames) < 30) {
        fprintf(stderr, "wlvsync: no presentation feedback (window hidden?)\n");
        return -1;
    }
    if (atomic_load(&g_clock) != CLOCK_MONOTONIC) {
        fprintf(stderr, "wlvsync: presentation clock %d is not CLOCK_MONOTONIC\n", atomic_load(&g_clock));
        return -1;
    }
    return 0;
}

void wlv_get(double *last_ms, double *refresh_ms) {
    *last_ms = (double)atomic_load(&g_last_ns) / 1e6;
    *refresh_ms = (double)atomic_load(&g_refresh_ns) / 1e6;
}

uint64_t wlv_frames(void) { return atomic_load(&g_frames); }

#ifdef WLV_TRACE
int main(void) {
    if (wlv_start()) return 1;
    while (getchar() != EOF) {}
    return 0;
}
#endif
