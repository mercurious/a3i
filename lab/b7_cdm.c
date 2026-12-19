/* B7, M1 Max only. Built and armed by b7_queue.py LABEL --cdm for its
 * private Honeykrisp server. Never preload in the session. Observe existing
 * compute commands after Mesa has merged streams and split submits. No extra
 * job, sync object, timestamp query, GPU wait or reuse of a timestamp pair.
 */
#define _GNU_SOURCE
#include <dlfcn.h>
#include <drm/asahi_drm.h>
#include <errno.h>
#include <inttypes.h>
#include <stdatomic.h>
#include <stdio.h>
#include <stdlib.h>
#include <sys/mman.h>
#include <time.h>
#include <unistd.h>

enum { LIMIT = 16384 };  /* 256 KiB, whole 16 KiB pages */
struct stamps { uint64_t start, end; };
static const volatile struct stamps *stamps;
static struct record {
    uint64_t before, device, after, returned;
    uint32_t queue;
} records[LIMIT];
static unsigned count;
static uint32_t object;
static int device_fd = -1;
static FILE *logfile;
static const volatile char *armed;
static atomic_flag busy = ATOMIC_FLAG_INIT;
static atomic_bool failed;
static int (*next_ioctl)(int, unsigned long, void *);

__attribute__((constructor)) static void init(void) {
    next_ioctl = dlsym(RTLD_NEXT, "drmIoctl");
    if (!next_ioctl) {
        fprintf(stderr, "b7_cdm: %s\n", dlerror());
        _exit(1);
    }
    const char *path = getenv("A3I_B7_CDM");
    if (path) {
        logfile = fopen(path, "w+ex");
        if (!logfile) {
            perror("b7_cdm: trace");
            _exit(1);
        }
    }
}

static uint64_t now(void) {
    struct timespec t;
    clock_gettime(CLOCK_MONOTONIC, &t);
    return t.tv_sec * UINT64_C(1000000000) + t.tv_nsec;
}

/* Same shared, writeback GEM policy as hk_CreateQueryPool. Both the object
 * and its GEM handle belong to the submitting DRM file. The CPU mapping
 * keeps the storage alive through driver teardown in this one-shot child. */
static int setup(int fd) {
    struct drm_asahi_params_global params = {0};
    struct drm_asahi_get_params get = {.pointer = (uintptr_t)&params, .size = sizeof(params)};
    if (next_ioctl(fd, DRM_IOCTL_ASAHI_GET_PARAMS, &get) || params.chip_id != 0x6001 ||
        params.command_timestamp_frequency_hz != 1000000000)
        return -1;
    struct drm_asahi_gem_create gem = {.size = LIMIT * sizeof(*stamps), .flags = DRM_ASAHI_GEM_WRITEBACK};
    if (next_ioctl(fd, DRM_IOCTL_ASAHI_GEM_CREATE, &gem))
        return -1;
    struct drm_asahi_gem_mmap_offset map = {.handle = gem.handle};
    if (next_ioctl(fd, DRM_IOCTL_ASAHI_GEM_MMAP_OFFSET, &map))
        return -1;
    stamps = mmap(NULL, gem.size, PROT_READ, MAP_SHARED, fd, map.offset);
    if (stamps == MAP_FAILED)
        return -1;
    struct drm_asahi_gem_bind_object bind = {
        .op = DRM_ASAHI_BIND_OBJECT_OP_BIND, .flags = DRM_ASAHI_BIND_OBJECT_USAGE_TIMESTAMPS,
        .handle = gem.handle, .range = gem.size,
    };
    if (next_ioctl(fd, DRM_IOCTL_ASAHI_GEM_BIND_OBJECT, &bind) || !bind.object_handle)
        return -1;
    object = bind.object_handle;
    device_fd = fd;
    fputs("R 1000000000\n", logfile);
    if (fflush(logfile))
        return -1;
    armed = mmap(NULL, 1, PROT_READ, MAP_SHARED, fileno(logfile), 0);
    return armed == MAP_FAILED ? -1 : 0;
}

static int submit(int fd, struct drm_asahi_submit *s) {
    if (device_fd < 0 && setup(fd))
        goto invalid;
    if (*armed != 'A')  /* no timestamps during loading */
        return next_ioctl(fd, DRM_IOCTL_ASAHI_SUBMIT, s);

    /* Private PR, HK_PERFTEST unset: one real command per native ioctl.
     * Never overwrite an application's timestamp, or edit an unknown layout. */
    if (fd != device_fd || count == LIMIT ||
        s->cmdbuf_size != sizeof(struct drm_asahi_cmd_header) + sizeof(struct drm_asahi_cmd_compute))
        goto invalid;
    struct drm_asahi_cmd_header *h = (void *)(uintptr_t)s->cmdbuf;
    struct drm_asahi_cmd_compute *cmd = (void *)(h + 1);
    if (h->cmd_type != DRM_ASAHI_CMD_COMPUTE || h->size != sizeof(*cmd) ||
        cmd->ts.start.handle || cmd->ts.end.handle)
        goto invalid;

    struct record *r = &records[count];
    r->queue = s->queue_id;
    struct drm_asahi_get_time clock = {0};
    r->before = now();
    if (next_ioctl(fd, DRM_IOCTL_ASAHI_GET_TIME, &clock))
        goto invalid;
    r->after = now();
    r->device = clock.gpu_timestamp;
    unsigned off = count++ * sizeof(*stamps);
    struct drm_asahi_timestamps saved = cmd->ts;
    cmd->ts.start = (struct drm_asahi_timestamp){object, off};
    cmd->ts.end = (struct drm_asahi_timestamp){object, off + sizeof(uint64_t)};
    int ret = next_ioctl(fd, DRM_IOCTL_ASAHI_SUBMIT, s);
    r->returned = now();
    cmd->ts = saved;
    if (ret)
        failed = 1;
    return ret;

invalid:
    failed = 1;
    fprintf(stderr, "b7_cdm: unsupported device, command or timestamp failure at %u (errno %d)\n", count, errno);
    return next_ioctl(fd, DRM_IOCTL_ASAHI_SUBMIT, s);
}

int drmIoctl(int fd, unsigned long request, void *arg) {
    if (!logfile || request != DRM_IOCTL_ASAHI_SUBMIT || failed)
        return next_ioctl(fd, request, arg);
    if (atomic_flag_test_and_set(&busy)) {
        failed = 1;  /* do not serialize concurrent queues to time them */
        return next_ioctl(fd, request, arg);
    }
    int ret = submit(fd, arg);
    atomic_flag_clear(&busy);
    return ret;
}

/* Off the timed path. The server has already waited on its normal fences.
 * A killed process, missing write or invalid trace cannot produce a verdict. */
__attribute__((destructor)) static void finish(void) {
    if (!logfile)
        return;
    for (unsigned i = 0; i < count; i++) {
        const struct record *r = &records[i];
        fprintf(logfile, "%u %u %"PRIu64" %"PRIu64" %"PRIu64" %"PRIu64" %"PRIu64" %"PRIu64"\n",
                i, r->queue, r->before, r->device, r->after, r->returned, stamps[i].start, stamps[i].end);
    }
    fprintf(logfile, "%c %u\n", failed ? 'X' : 'E', count);
    fclose(logfile);
}
