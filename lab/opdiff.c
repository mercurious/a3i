/* opdiff: hash every observed node of one prompt pass, to find the first op whose output a paced
 * run changes. Run it twice, once without and once with GGML_VK_PACE_* in the environment, and
 * diff the two outputs (DOSSIER.md §4.160).
 *
 *   gcc -O2 -o opdiff opdiff.c -I../build-src/include -I../build-src/ggml/include \
 *       -L../build-a3i/bin -Wl,-rpath,$PWD/../build-a3i/bin -lllama -lggml -lggml-base
 *   ./opdiff MODEL.gguf PROMPT.txt N_TOKENS [MATCH] > out.txt
 *
 * MATCH picks the nodes observed: a name prefix ("l_out" for each layer's output, the default),
 * "-N" for every node of layer N, or "*" for every node. Each observed node ends a graph split,
 * so fewer observed nodes keep the scheduler's graphs, and the backend's fusion, closer to a
 * server's. Context 16384, flash attention on, batch = ubatch = 512, all layers on the GPU, as
 * the shipped preset on an 8 GB Mac. Line: index name op type ne0..3 fnv1a64 [sum sumabs].
 * OPDIFF_DUMP=NAME writes the first observed node of that name, raw, to OPDIFF_DUMP_FILE.
 */
#define _GNU_SOURCE
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <math.h>
#include "llama.h"
#include "ggml-backend.h"

static const char *match = "l_out";
static long seen;
static uint8_t *buf;
static size_t cap;

static int wanted(const struct ggml_tensor *t) {
    if (!strcmp(match, "*")) return 1;
    if (match[0] == '-') {
        size_t n = strlen(t->name), m = strlen(match);
        return n >= m && !strcmp(t->name + n - m, match);
    }
    return !strncmp(t->name, match, strlen(match)) || !strncmp(t->name, "result", 6);
}

static bool observe(struct ggml_tensor *t, bool ask, void *user) {
    (void)user;
    if (ask) return wanted(t);
    size_t n = ggml_nbytes(t);
    if (n > cap) { cap = n; buf = realloc(buf, cap); if (!buf) { perror("realloc"); exit(1); } }
    ggml_backend_tensor_get(t, buf, 0, n);
    const char *dump = getenv("OPDIFF_DUMP");
    if (dump && !strcmp(dump, t->name)) {
        FILE *d = fopen(getenv("OPDIFF_DUMP_FILE"), "wb");
        if (!d || fwrite(buf, 1, n, d) != n || fclose(d)) { perror("OPDIFF_DUMP_FILE"); exit(1); }
        unsetenv("OPDIFF_DUMP");
    }
    uint64_t h = 1469598103934665603ULL;
    for (size_t i = 0; i < n; i++) { h ^= buf[i]; h *= 1099511628211ULL; }
    printf("%ld %s %s %s %lld %lld %lld %lld %016llx", seen++, t->name, ggml_op_desc(t), ggml_type_name(t->type),
           (long long)t->ne[0], (long long)t->ne[1], (long long)t->ne[2], (long long)t->ne[3], (unsigned long long)h);
    if (t->type == GGML_TYPE_F32 && ggml_is_contiguous(t)) {
        const float *f = (const float *)buf;
        double s = 0, a = 0;
        for (size_t i = 0; i < n / 4; i++) { s += f[i]; a += fabs(f[i]); }
        printf(" %.9g %.9g", s, a);
    }
    putchar('\n');
    return true;
}

int main(int argc, char **argv) {
    if (argc < 4) { fprintf(stderr, "usage: %s MODEL PROMPT N_TOKENS [MATCH]\n", argv[0]); return 2; }
    if (argc > 4) match = argv[4];
    int want = atoi(argv[3]);
    FILE *f = fopen(argv[2], "rb");
    if (!f) { perror(argv[2]); return 1; }
    static char text[1 << 20];
    size_t len = fread(text, 1, sizeof text - 1, f);
    fclose(f);
    text[len] = 0;

    ggml_backend_load_all();
    llama_backend_init();
    struct llama_model_params mp = llama_model_default_params();
    mp.n_gpu_layers = -1;
    struct llama_model *model = llama_model_load_from_file(argv[1], mp);
    if (!model) { fprintf(stderr, "opdiff: model load failed\n"); return 1; }
    const struct llama_vocab *vocab = llama_model_get_vocab(model);
    static llama_token tok[1 << 18];
    int n = llama_tokenize(vocab, text, (int)len, tok, 1 << 18, true, false);
    if (n < want) { fprintf(stderr, "opdiff: prompt has %d tokens, %d asked\n", n, want); return 1; }

    struct llama_context_params cp = llama_context_default_params();
    cp.n_ctx = 16384;
    cp.n_batch = cp.n_ubatch = 512;
    cp.flash_attn_type = LLAMA_FLASH_ATTN_TYPE_ENABLED;
    cp.cb_eval = observe;
    struct llama_context *ctx = llama_init_from_model(model, cp);
    if (!ctx) { fprintf(stderr, "opdiff: context failed\n"); return 1; }
    for (int i = 0; i < want; i += 512) {
        int k = want - i < 512 ? want - i : 512;
        if (llama_decode(ctx, llama_batch_get_one(tok + i, k))) { fprintf(stderr, "opdiff: decode failed at %d\n", i); return 1; }
    }
    fflush(stdout);
    llama_free(ctx);
    llama_model_free(model);
    return 0;
}
