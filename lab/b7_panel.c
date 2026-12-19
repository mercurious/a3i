// b7_panel.py builds this against the ggml ABI. Verify every output byte
// against the installed CPU library before timing small representative graphs.
#define _GNU_SOURCE
#include "ggml-cpu.h"
#include "ggml-quants.h"
#include <dlfcn.h>
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>

static unsigned state = 0x457ae228;
static unsigned draw(void) {
    state ^= state << 13;
    state ^= state >> 17;
    state ^= state << 5;
    return state;
}

static double now(void) {
    struct timespec t;
    clock_gettime(CLOCK_MONOTONIC, &t);
    return t.tv_sec + t.tv_nsec * 1e-9;
}

static void init_weights(struct ggml_tensor * a) {
    uint8_t * raw = a->data;
    for (size_t i = 0; i < ggml_nbytes(a); ++i) raw[i] = draw();
    for (int64_t i = 0; i < ggml_nelements(a)/QK_K; ++i) {
        uint16_t values[] = {0x1800 + draw()%8192, 0x1800 + draw()%8192};
        if (a->type == GGML_TYPE_Q6_K) ((block_q6_K *) raw)[i].d = values[0];
        else memcpy(raw + i*a->nb[0], values, a->type == GGML_TYPE_IQ4_XS ? 2 : 4);
    }
}

static void compute(struct ggml_cgraph * graph, struct ggml_cplan * plan) {
    if (ggml_graph_compute(graph, plan) != GGML_STATUS_SUCCESS) abort();
}

static size_t run(enum ggml_type type, int m, int n, int k, int planes, int pad, int threads, FILE * ref, int write_ref) {
    struct ggml_context * ctx = ggml_init((struct ggml_init_params){.mem_size = 64u << 20});
    struct ggml_tensor * a = ggml_new_tensor_2d(ctx, type, k, m);
    struct ggml_tensor * b = ggml_new_tensor_3d(ctx, GGML_TYPE_F32, k + pad, n, planes);
    init_weights(a);
    float * src = b->data;
    for (int64_t i = 0; i < ggml_nelements(b); ++i) {
        src[i] = (i % 257 < 240) ? ((int)(draw() % 999999) - 499999) * 1e-5f : 0;
    }
    if (n > 4) memset(src, 0, k * sizeof(float));
    if (pad) b = ggml_view_2d(ctx, b, k, n, b->nb[1], 0);
    struct ggml_tensor * dst = ggml_mul_mat(ctx, a, b);
    struct ggml_cgraph * graph = ggml_new_graph(ctx);
    ggml_build_forward_expand(graph, dst);
    struct ggml_cplan plan = ggml_graph_plan(graph, threads, NULL);
    plan.work_data = malloc(plan.work_size);
    if (!plan.work_data) abort();
    compute(graph, &plan);
    const size_t count = ggml_nelements(dst);
    const float * actual = dst->data;
    if (ref) {
        for (size_t i = 0; i < count; ++i) {
            if (!isfinite(actual[i])) abort();
            if (write_ref) {
                if (fwrite(actual + i, sizeof(float), 1, ref) != 1) abort();
            } else {
                float expected;
                if (fread(&expected, sizeof(expected), 1, ref) != 1) abort();
                if (memcmp(&expected, actual + i, sizeof(expected))) {
                    fprintf(stderr, "%s m=%d n=%d k=%d planes=%d pad=%d ithreads=%d [%zu]: %a != %a\n",
                            ggml_type_name(type), m, n, k, planes, pad, threads, i, actual[i], expected);
                    exit(1);
                }
            }
        }
    } else {
        const double begin = now();
        int reps = 0;
        double elapsed;
        do {
            compute(graph, &plan);
            ++reps;
            elapsed = now() - begin;
        } while (elapsed < 0.018 || reps < 3);
        printf("%s %d %d %d %d %.3f\n", ggml_type_name(type), m, n, k, reps, 1e6 * elapsed / reps);
    }
    free(plan.work_data);
    ggml_free(ctx);
    return count;
}

int main(int argc, char ** argv) {
    if (argc != 2 && argc != 3) return 2;
    const int write_ref = !strcmp(argv[1], "record");
    FILE * ref = argc == 3 ? fopen(argv[2], write_ref ? "wbx" : "rb") : NULL;
    if (argc == 3 && !ref) return 2;
    ggml_cpu_init();
    Dl_info info;
    // A function pointer from the main executable can name its PLT entry.
    if (!dladdr(dlsym(RTLD_NEXT, "ggml_graph_compute"), &info)) return 2;
    fprintf(stderr, "CPU %s\n", info.dli_fname);
    const enum ggml_type types[] = {GGML_TYPE_Q5_K, GGML_TYPE_IQ4_XS, GGML_TYPE_Q4_K, GGML_TYPE_Q6_K};
    size_t total = 0;
    for (size_t t = 0; t < sizeof(types)/sizeof(*types); ++t) {
        if (!ref) {
            const int widths[] = {1, 4, 8, 16, 64};
            for (int i = 0; i < 5; ++i) run(types[t], 2048, widths[i], 5120, 1, 0, i ? 4 : 6, NULL, 0);
            continue;
        }
        const int widths[] = {1, 2, 3, 4, 5, 6, 7, 8, 9, 15, 16, 17, 63, 64, 71, 92, 233, 276, 305, 511, 512};
        for (size_t i = 0; i < sizeof(widths)/sizeof(widths[0]); ++i) {
            total += run(types[t], 65, widths[i], 768, 1, 0, i % 2 ? 1 : 4, ref, write_ref);
        }
        for (int m = 31; m <= 33; ++m) total += run(types[t], m, 7, 256, 1, 0, 4, ref, write_ref);
        total += run(types[t], 127, 9, 5120, 1, 0, 4, ref, write_ref);
        total += run(types[t], 128, 16, 17408, 1, 0, 4, ref, write_ref);
        total += run(types[t], 64, 7, 6144, 2, 0, 4, ref, write_ref);
        total += run(types[t], 64, 8, 512, 1, 12, 4, ref, write_ref);
    }
    if (ref) {
        if (!write_ref && (fgetc(ref) != EOF || ferror(ref))) abort();
        if (fclose(ref)) abort();
        printf("%s %zu\n", write_ref ? "recorded" : "matched", total);
    }
    return 0;
}
