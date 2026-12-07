// cpuprobe: stand-in for a UI thread (a3i lab).
//
//   cpuprobe calib <target_ms>     print loop count that takes target_ms on this (idle) core
//   cpuprobe run <hz> <loops>      every period: measure wake latency, time a fixed
//                                  register-only work quantum of <loops>, then time a
//                                  16 MiB memcpy. Runs until SIGINT/SIGTERM, prints one
//                                  JSON line.
//
// wake    = how late the scheduler runs an interactive thread.
// quantum = how long a fixed slice of pure-CPU UI work takes once running (grows when
//           the thread is pushed to an E-core, a slow frequency, or preempted).
// memcpy  = how long a DRAM-bound slice takes (grows when inference threads saturate
//           the shared memory bus).
#define _GNU_SOURCE
#include <signal.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>

#define MAX_SAMPLES (1u << 20)
#define MEM_BYTES (16u << 20)

static volatile sig_atomic_t g_stop;
static void on_sig(int s) { (void)s; g_stop = 1; }

static double now_ms(void) {
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return ts.tv_sec * 1e3 + ts.tv_nsec / 1e6;
}

static volatile uint64_t g_sink;
static void quantum(uint64_t loops) {
    uint64_t x = 88172645463325252ull;
    for (uint64_t i = 0; i < loops; i++) {
        x ^= x << 13;
        x ^= x >> 7;
        x ^= x << 17;
    }
    g_sink = x;
}

static int cmp_f(const void *a, const void *b) {
    float x = *(const float *)a, y = *(const float *)b;
    return (x > y) - (x < y);
}

static float pct(const float *s, uint32_t n, double p) {
    return n ? s[(uint32_t)(p * (n - 1) + 0.5)] : 0;
}

static void stats(const char *name, float *v, uint32_t n) {
    qsort(v, n, sizeof(float), cmp_f);
    printf("\"%s\":{\"p50_ms\":%.3f,\"p90_ms\":%.3f,\"p99_ms\":%.3f,\"max_ms\":%.3f}", name,
           pct(v, n, 0.5), pct(v, n, 0.9), pct(v, n, 0.99), n ? v[n - 1] : 0);
}

int main(int argc, char **argv) {
    if (argc == 3 && !strcmp(argv[1], "calib")) {
        double target = atof(argv[2]);
        uint64_t loops = 1000000;
        double best = 1e9;
        // Warm the core up, then take the fastest of several timings.
        for (int i = 0; i < 200; i++) {
            double t0 = now_ms();
            quantum(loops);
            double dt = now_ms() - t0;
            if (dt < best) best = dt;
        }
        printf("%llu\n", (unsigned long long)(loops * target / best));
        return 0;
    }
    if (argc != 4 || strcmp(argv[1], "run")) {
        fprintf(stderr, "usage: cpuprobe calib <target_ms> | run <hz> <loops>\n");
        return 2;
    }
    double period_ms = 1e3 / atof(argv[2]);
    uint64_t loops = strtoull(argv[3], NULL, 10);
    signal(SIGINT, on_sig);
    signal(SIGTERM, on_sig);
    float *wake = malloc(MAX_SAMPLES * sizeof(float));
    float *work = malloc(MAX_SAMPLES * sizeof(float));
    float *mem = malloc(MAX_SAMPLES * sizeof(float));
    char *src = malloc(MEM_BYTES), *dst = malloc(MEM_BYTES);
    memset(src, 1, MEM_BYTES);
    memset(dst, 2, MEM_BYTES);
    uint32_t n = 0;
    double start = now_ms(), next = start + period_ms;
    while (!g_stop && n < MAX_SAMPLES) {
        struct timespec ts = {.tv_sec = (time_t)(next / 1e3),
                              .tv_nsec = (long)((next - (double)(time_t)(next / 1e3) * 1e3) * 1e6)};
        clock_nanosleep(CLOCK_MONOTONIC, TIMER_ABSTIME, &ts, NULL);
        double t0 = now_ms();
        quantum(loops);
        double t1 = now_ms();
        memcpy(dst, src, MEM_BYTES);
        g_sink += (unsigned char)dst[n % MEM_BYTES];
        double t2 = now_ms();
        wake[n] = (float)(t0 - next);
        work[n] = (float)(t1 - t0);
        mem[n] = (float)(t2 - t1);
        n++;
        do next += period_ms; while (next <= t2);
    }
    printf("{\"mode\":\"cpuprobe\",\"n\":%u,\"elapsed_s\":%.2f,", n, (now_ms() - start) / 1e3);
    stats("wake", wake, n);
    printf(",");
    stats("quantum", work, n);
    printf(",");
    stats("memcpy", mem, n);
    printf("}\n");
    return 0;
}
