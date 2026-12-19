// Compare GGUF-order ARM dots to the loaded CPU backend. See lab/README.md.
// Every result must match bit for bit before timing, including incomplete
// groups of blocks. Estimate kernel cost, not speed of a model or a token.
#define _GNU_SOURCE
#include "ggml-cpu.h"
#include "ggml-quants.h"
#include "ggml-cpu/quants.h"

#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>

static uint32_t state = 0x73915c32;
static uint32_t draw(void) {
    state ^= state << 13;
    state ^= state >> 17;
    state ^= state << 5;
    return state;
}

static void fill(void * p, size_t n) {
    for (size_t i = 0; i < n; ++i) ((uint8_t *) p)[i] = draw();
}

static double ns(void) {
    struct timespec ts;
    clock_gettime(CLOCK_THREAD_CPUTIME_ID, &ts);
    return 1e9 * ts.tv_sec + ts.tv_nsec;
}

static double bench(ggml_vec_dot_t fn, int k, int rows, const char * x, size_t stride, const block_q8_K * y) {
    float result;
    const int passes = 1 + 500000 / (rows * (k / QK_K));
    const double start = ns();
    for (int i = 0; i < passes; ++i) {
        for (int j = 0; j < rows; ++j) {
            fn(k, &result, 0, x + stride*j, 0, y, 0, 1);
        }
    }
    return (ns() - start) / (passes * rows * (k / QK_K));
}

static void compare(enum ggml_type type, ggml_vec_dot_t candidate, int k) {
    const char * name = ggml_type_name(type);
    const ggml_vec_dot_t reference = ggml_get_type_traits_cpu(type)->vec_dot;
    const int blocks = k / QK_K;
    const int rows = 512;
    const size_t stride = ggml_row_size(type, k);
    char * data = malloc(rows * stride);
    block_q8_K * y = malloc(blocks * sizeof(*y));
    if (!reference || reference == candidate || !data || !y) abort();
    fill(data, rows * stride);
    for (int j = 0; j < rows; ++j) {
        char * x = data + stride * j;
        if (j < 2) memset(x, j ? 0xff : 0, stride);
        for (int i = 0; i < blocks; ++i) {
            if (type == GGML_TYPE_Q5_K) {
                block_q5_K * q = (block_q5_K *) x + i;
                q->d = 0x1800 + draw() % 8192;
                q->dmin = 0x1800 + draw() % 8192;
            } else {
                block_iq4_xs * q = (block_iq4_xs *) x + i;
                q->d = 0x1400 + draw() % 8192;
            }
            y[i].d = ((int) (draw() % 65535) - 32767) / 1e6f;
            fill(y[i].qs, QK_K);
            if (j < 4) memset(y[i].qs, j % 2 ? 127 : -128, QK_K);
            for (int b = 0; b < QK_K / 16; ++b) {
                int sum = 0;
                for (int u = 0; u < 16; ++u) sum += y[i].qs[b*16 + u];
                y[i].bsums[b] = sum;
            }
        }
        float a, b;
        reference(k, &a, 0, x, 0, y, 0, 1);
        candidate(k, &b, 0, x, 0, y, 0, 1);
        if (memcmp(&a, &b, sizeof(float))) {
            fprintf(stderr, "%s k=%d row=%d: %a != %a\n", name, k, j, a, b);
            exit(1);
        }
    }
    printf("%s k=%d exact=%d", name, k, rows);
    if (k >= 5120) {
        const ggml_vec_dot_t order[] = {reference, candidate, candidate, reference, reference, candidate};
        for (int i = 0; i < 6; ++i) {
            double dt = bench(order[i], k, rows, data, stride, y);
            printf(" %s=%.3f", order[i] == reference ? "stock" : "neon", dt);
        }
    }
    puts("");
    free(y);
    free(data);
}

int main(void) {
    ggml_cpu_init();
    const int widths[] = {256, 512, 768, 1280, 5120, 6144, 17408};
    for (size_t i = 0; i < sizeof(widths) / sizeof(*widths); ++i) {
        compare(GGML_TYPE_Q5_K, ggml_vec_dot_q5_K_q8_K, widths[i]);
        compare(GGML_TYPE_IQ4_XS, ggml_vec_dot_iq4_xs_q8_K, widths[i]);
    }
    return 0;
}
