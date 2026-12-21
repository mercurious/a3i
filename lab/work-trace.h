// Trace-only overlay for a private 6-thread hybrid on Linux, not a timed build.
// Each worker writes only its own lane. The coordinator dumps the lanes after
// leaving the parallel region, never inside a measured node or at a new fence.
#include <sched.h>
#include <sys/resource.h>

#define WORK_NTH 6
#define WORK_IDS 16

struct work_mark {
    uint64_t begin, end, internal;
};

struct work_cpu {
    uint64_t begin, ns;
    int32_t first, last, switches, migrations;
};

struct work_trace {
    const char * path;
    uint64_t begin;
    int n;
    struct work_cpu cpu[WORK_NTH];
    int32_t * ids;
    struct work_mark lane[];
};

static _Thread_local struct work_mark * work_current;

static inline uint64_t work_clock(clockid_t clock) {
    struct timespec ts;
    clock_gettime(clock, &ts);
    return (uint64_t) ts.tv_sec * 1000000000 + ts.tv_nsec;
}

static struct work_trace * work_open(int n, int nth) {
    const char * path = getenv("A3I_WORK_TRACE");
    if (!path || nth != WORK_NTH || n == 0) {
        return NULL;
    }
    struct work_trace * tr = calloc(1, sizeof(*tr) + (size_t)n*nth*sizeof(struct work_mark));
    GGML_ASSERT(tr);
    tr->path = path;
    tr->n = n;
    tr->ids = calloc((size_t)n*WORK_IDS, sizeof(int32_t));
    GGML_ASSERT(tr->ids);
    tr->begin = work_clock(CLOCK_MONOTONIC);
    return tr;
}

static int work_switches(void) {
    struct rusage ru;
    getrusage(RUSAGE_THREAD, &ru);
    return (int) (ru.ru_nivcsw + ru.ru_nvcsw);
}

static void work_enter(struct work_trace * tr, int ith, int nth) {
    if (!tr) {
        return;
    }
    GGML_ASSERT(nth == WORK_NTH);
    tr->cpu[ith] = (struct work_cpu) {
        .begin = work_clock(CLOCK_THREAD_CPUTIME_ID), .first = sched_getcpu(), .switches = work_switches(),
    };
}

static void work_leave(struct work_trace * tr, int ith) {
    if (!tr) {
        return;
    }
    struct work_cpu * cpu = &tr->cpu[ith];
    cpu->ns = work_clock(CLOCK_THREAD_CPUTIME_ID) - cpu->begin;
    cpu->last = sched_getcpu();
    cpu->switches = work_switches() - cpu->switches;
    cpu->migrations = cpu->first != cpu->last; // lower bound, not a migration counter
}

static void work_start(struct work_trace * tr, int ith, int i, const struct ggml_tensor * node) {
    if (!tr) {
        return;
    }
    if (ith == 0 && node->op == GGML_OP_MUL_MAT_ID) {
        // Copy while the input is still valid. A later operation can reuse it.
        const struct ggml_tensor * ids = node->src[2];
        GGML_ASSERT(ids->type == GGML_TYPE_I32 && ids->ne[0] <= WORK_IDS && ids->ne[1] == 1);
        for (int j = 0; j < ids->ne[0]; ++j) {
            memcpy(&tr->ids[i*WORK_IDS+j], (const char *) ids->data + j*ids->nb[0], sizeof(int32_t));
        }
    }
    work_current = &tr->lane[ith*tr->n + i];
    work_current->begin = work_clock(CLOCK_MONOTONIC);
}

static void work_stop(void) {
    if (work_current) {
        work_current->end = work_clock(CLOCK_MONOTONIC);
        work_current = NULL;
    }
}

static void work_dump(struct work_trace * tr, const struct ggml_cgraph * graph) {
    if (!tr) {
        return;
    }
    uint64_t end = work_clock(CLOCK_MONOTONIC);
    FILE * f = fopen(tr->path, "ab");
    GGML_ASSERT(f);
    // Header: envelope and six CPU observations. Record: op, storage and
    // selected ids, then start, completion and time at internal barriers per lane.
    int count = 0;
    for (int i = 0; i < tr->n; ++i) {
        count += tr->lane[i].begin != 0;
    }
    uint64_t header[] = {tr->begin, end, count};
    GGML_ASSERT(fwrite(header, sizeof(header), 1, f) == 1);
    GGML_ASSERT(fwrite(tr->cpu, sizeof(tr->cpu), 1, f) == 1);
    for (int i = 0; i < tr->n; ++i) {
        if (!tr->lane[i].begin) {
            continue;
        }
        const struct ggml_tensor * node = graph->nodes[i];
        const struct ggml_tensor * w = node->src[0];
        const bool routed = node->op == GGML_OP_MUL_MAT_ID;
        const bool product = routed || node->op == GGML_OP_MUL_MAT;
        struct {
            uint64_t weight_bytes;
            int32_t index, k, m, top;
            char op[32], type[16], name[48];
            int32_t ids[WORK_IDS];
            struct work_mark times[WORK_NTH];
        } rec = {.index = i};
        snprintf(rec.op, sizeof(rec.op), "%s", ggml_op_name(node->op));
        snprintf(rec.name, sizeof(rec.name), "%.47s", node->name);
        if (product) {
            snprintf(rec.type, sizeof(rec.type), "%s", ggml_type_name(w->type));
            rec.k = w->ne[0];
            rec.m = w->ne[1];
            rec.top = routed ? node->src[2]->ne[0] : 0;
            rec.weight_bytes = routed ? ggml_row_size(w->type, rec.k)*rec.m*rec.top : ggml_nbytes(w);
            memcpy(rec.ids, &tr->ids[i*WORK_IDS], sizeof(rec.ids));
        }
        for (int j = 0; j < WORK_NTH; ++j) {
            rec.times[j] = tr->lane[j*tr->n+i];
        }
        _Static_assert(sizeof(rec) == 328, "decode record");
        GGML_ASSERT(fwrite(&rec, sizeof(rec), 1, f) == 1);
    }
    GGML_ASSERT(fclose(f) == 0);
    free(tr->ids);
    free(tr);
}
