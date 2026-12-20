// Private Qwen4 proposal graph only. The target still ranks every token,
// including every omitted proposal row. Preserve actual ids and chat controls.
#pragma once
#include <math.h>

enum { A3I_DRAFT_PREFIX = 49152, A3I_DRAFT_TAIL = 1024 };

static inline struct ggml_tensor * a3i_draft_scores(struct ggml_context *ctx,
        struct ggml_tensor *w, struct ggml_tensor *x) {
    const int64_t vocab=w->ne[1], tail=vocab-A3I_DRAFT_TAIL;
    GGML_ASSERT(tail>A3I_DRAFT_PREFIX && ggml_nrows(x)==1 && w->type==GGML_TYPE_Q6_K);
    struct ggml_tensor *start=ggml_view_2d(ctx,w,w->ne[0],A3I_DRAFT_PREFIX,w->nb[1],0);
    struct ggml_tensor *end=ggml_view_2d(ctx,w,w->ne[0],A3I_DRAFT_TAIL,w->nb[1],tail*w->nb[1]);
    struct ggml_tensor *scores=ggml_fill(ctx,ggml_new_tensor_1d(ctx,GGML_TYPE_F32,vocab),-INFINITY);
    scores=ggml_set_1d_inplace(ctx,scores,ggml_mul_mat(ctx,start,x),0);
    return ggml_set_1d_inplace(ctx,scores,ggml_mul_mat(ctx,end,x),tail*sizeof(float));
}
