// run.Gears only, preloaded in the lab's es2gears_wayland. No waits in the
// measurement. SIGTERM requests a clean exit on the thread owning EGL, not
// destruction of a GPU address space with draws still in flight.
#define _GNU_SOURCE
#include <EGL/egl.h>
#include <dlfcn.h>
#include <signal.h>
#include <stdatomic.h>
#include <stdio.h>
#include <stdlib.h>

static atomic_int stopping;

__attribute__((constructor)) static void line_buffered(void) {
    setvbuf(stdout, NULL, _IOLBF, 0);
}

static void stop(int signo) {
    (void) signo;
    atomic_store_explicit(&stopping, 1, memory_order_relaxed);
}

EGLBoolean eglSwapBuffers(EGLDisplay display, EGLSurface surface) {
    static PFNEGLSWAPBUFFERSPROC swap;
    if (!swap) {
        swap = (PFNEGLSWAPBUFFERSPROC) dlsym(RTLD_NEXT, "eglSwapBuffers");
        struct sigaction action = { .sa_handler = stop, .sa_flags = SA_RESTART };
        sigemptyset(&action.sa_mask);
        if (!swap || sigaction(SIGTERM, &action, NULL)) _Exit(2);
        puts("a3i: gears stop armed");
    }
    if (!atomic_load_explicit(&stopping, memory_order_relaxed)) return swap(display, surface);

    EGLContext context = eglGetCurrentContext();
    if (!eglWaitClient()) _Exit(3);
    if (!eglMakeCurrent(display, EGL_NO_SURFACE, EGL_NO_SURFACE, EGL_NO_CONTEXT) ||
            !eglDestroySurface(display, surface) || !eglDestroyContext(display, context) ||
            !eglTerminate(display)) _Exit(4);
    _Exit(0);
}
