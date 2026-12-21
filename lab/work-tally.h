// Private verification diagnostic, not part of any timed worker. Per-worker
// node intervals include internal synchronization. No new graph barriers.
#pragma once

typedef struct {
    uint64_t start, end;
} work_interval;

struct work_tally {
    const char *path;
    uint64_t start;
    int nodes, threads;
    int * distinct;
    work_interval marks[];
};

static uint64_t tally_now(void) {
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC,&ts);
    return ts.tv_sec*1000000000ul + ts.tv_nsec;
}

static struct work_tally * tally_open(int nodes, int threads) {
    const char *path = getenv("A3I_WORK_TALLY");
    if (!path || !nodes) return NULL;
    struct work_tally *t = calloc(1,sizeof(*t)+(size_t)nodes*threads*sizeof(work_interval));
    GGML_ASSERT(t);
    t->path = path;
    t->nodes = nodes;
    t->threads = threads;
    t->distinct = calloc(nodes,sizeof(int));
    GGML_ASSERT(t->distinct);
    t->start = tally_now();
    return t;
}

static inline work_interval * tally_begin(struct work_tally *t, int ith, int i, const struct ggml_tensor *node) {
    if (!t) return NULL;
    work_interval *slot = &t->marks[ith*t->nodes+i];
    slot->start = tally_now();
    if (!ith && node->op==GGML_OP_MUL_MAT_ID) {
        // Snapshot the union, not a guess from serially generated tokens.
        // The prefill may have hundreds of positions; skip its route count.
        const struct ggml_tensor *ids = node->src[2];
        if (ids->ne[1]<=4 && node->src[0]->ne[2]<=256) {
            uint64_t seen[4] = {0};
            GGML_ASSERT(ids->type==GGML_TYPE_I32);
            for (int p=0; p<ids->ne[1]; ++p) {
                for (int j=0; j<ids->ne[0]; ++j) {
                    int32_t id;
                    memcpy(&id,(const char *)ids->data+p*ids->nb[1]+j*ids->nb[0],sizeof(id));
                    if (id<0) continue;
                    GGML_ASSERT(id<node->src[0]->ne[2]);
                    seen[id/64] |= UINT64_C(1)<<(id%64);
                }
            }
            for (int j=0; j<4; ++j) t->distinct[i]+=__builtin_popcountll(seen[j]);
        }
    }
    return slot;
}

static void tally_close(struct work_tally *t, const struct ggml_cgraph *graph) {
    if (!t) return;
    uint64_t end=tally_now();
    FILE *f=fopen(t->path,"ab");
    GGML_ASSERT(f);
    uint64_t count=0;
    for (int i=0; i<t->nodes; ++i) count+=t->marks[i].end!=0;
    const uint64_t head[]={t->start,end,t->threads,count};
    GGML_ASSERT(fwrite(head,sizeof(head),1,f)==1);
    for (int i=0; i<t->nodes; ++i) {
        if (!t->marks[i].end) continue;
        uint64_t a=UINT64_MAX,b=0;
        for (int j=0; j<t->threads; ++j) {
            const work_interval m=t->marks[j*t->nodes+i];
            GGML_ASSERT(m.start && m.start<=m.end);
            if (m.start<a) a=m.start;
            if (m.end>b) b=m.end;
        }
        const struct ggml_tensor *node=graph->nodes[i];
        const bool routed=node->op==GGML_OP_MUL_MAT_ID;
        const bool dense=node->op==GGML_OP_MUL_MAT;
        struct {
            uint64_t first,last,bytes;
            int32_t k,m,width,selected,distinct,type;
            char op[32];
        } r={.first=a,.last=b,.type=-1};
        if (routed || dense) {
            const struct ggml_tensor *w=node->src[0];
            r.k=w->ne[0]; r.m=w->ne[1]; r.type=w->type;
            r.width=routed?node->src[2]->ne[1]:node->ne[1];
            r.bytes=routed?ggml_row_size(w->type,r.k)*r.m:ggml_nbytes(w);
            r.selected=routed?node->src[2]->ne[0]*r.width:1;
            r.distinct=routed?t->distinct[i]:1;
            snprintf(r.op,sizeof(r.op),"%s %s",routed?"routed":"dense",ggml_type_name(w->type));
        } else {
            snprintf(r.op,sizeof(r.op),"%s",ggml_op_name(node->op));
        }
        _Static_assert(sizeof(r)==80,"tally record");
        GGML_ASSERT(fwrite(&r,sizeof(r),1,f)==1);
    }
    GGML_ASSERT(fclose(f)==0);
    free(t->distinct);
    free(t);
}
