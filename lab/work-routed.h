// Reuse the release's four-position activation panel for multiple hits on
// one expert. The caller has quantized all activations and grouped the ids.
#pragma once

namespace a3i {

template<class Block>
static void routed_rows(const ggml_tensor *w, const char *bank, const panel *input, int blocks,
                        float *const columns[4], int n, int64_t begin, int64_t end) {
    for (int64_t row=begin; row<end; ++row) {
        const Block *weights=reinterpret_cast<const Block *>(bank+row*w->nb[1]);
        const float32x4_t sums=product(weights,input,blocks);
        for (int i=0; i<n; ++i) columns[i][row]=sums[i];
    }
}

static bool multi_hit(const ggml_compute_params *p, ggml_tensor *dst, int64_t expert,
                      int64_t count, const int32_t *rows) {
    const auto *w=dst->src[0], *x=dst->src[1];
    if (count<2 || count>4 || p->nth!=6 || x->ne[2]!=4 || x->type!=GGML_TYPE_F32 ||
            w->ne[0]>8*QK_K || w->ne[1]<32 || w->extra || !ggml_is_contiguous_rows(w) ||
            (w->type!=GGML_TYPE_Q4_K && w->type!=GGML_TYPE_Q5_K && w->type!=GGML_TYPE_Q6_K)) return false;
    const int blocks=w->ne[0]/QK_K;
    const block_q8_K *inputs[4];
    float *columns[4];
    for (int i=0; i<count; ++i) {
        const int slot=rows[2*i], pos=rows[2*i+1];
        const int64_t col=pos*x->ne[1]+slot%x->ne[1];
        inputs[i]=static_cast<const block_q8_K *>(p->wdata)+col*blocks;
        columns[i]=reinterpret_cast<float *>(static_cast<char *>(dst->data)+slot*dst->nb[1]+pos*dst->nb[2]);
    }
    // Private scratch avoids a barrier for every selected expert. Pad
    // missing lanes with the first input; never write the corresponding sums.
    panel packed[8];
    for (int b=0; b<blocks; ++b) {
        block_q8_K q[4];
        for (int i=0; i<4; ++i) q[i]=inputs[i<count?i:0][b];
        pack(packed[b],q);
    }
    const char *bank=static_cast<const char *>(w->data)+expert*w->nb[2];
    const int64_t begin=w->ne[1]*p->ith/p->nth, end=w->ne[1]*(p->ith+1)/p->nth;
    if (w->type==GGML_TYPE_Q4_K) routed_rows<block_q4_K>(w,bank,packed,blocks,columns,count,begin,end);
    if (w->type==GGML_TYPE_Q5_K) routed_rows<block_q5_K>(w,bank,packed,blocks,columns,count,begin,end);
    if (w->type==GGML_TYPE_Q6_K) routed_rows<block_q6_K>(w,bank,packed,blocks,columns,count,begin,end);
    return true;
}

}
