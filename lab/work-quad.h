// Only the transient activation is rearranged. The original dot uses 32
// elements per scale and two independent four-lane accumulators per output.
#pragma once

#ifdef A3I_MATVEC
static inline float32x4_t a3i_horizontal4(const float32x4_t v[4]) {
    return vpaddq_f32(vpaddq_f32(v[0],v[1]),vpaddq_f32(v[2],v[3]));
}

static inline void a3i_quad_rows(const block_q8_0 * a, int64_t blocks, const int8_t * qs,
        const ggml_half * ds, char * out, size_t pitch) {
    float32x4_t acc[2][4] = {0};
    for (int64_t i=0; i<blocks; i+=2) {
        for (int j=0; j<2; ++j) {
            const int64_t at=i+j;
            const int8x16_t lo=vld1q_s8(a[at].qs), hi=vld1q_s8(a[at].qs+16);
            float16x4_t d;
            memcpy(&d,ds+4*at,sizeof(d));
            const float32x4_t scale=vmulq_n_f32(vcvt_f32_f16(d),a3i_q8_scale(a+at));
            for (int c=0; c<4; ++c) {
                const int8_t * b=qs+(4*at+c)*QK8_0;
                int32x4_t dot=vdotq_s32(vdupq_n_s32(0),lo,vld1q_s8(b));
                dot=vdotq_s32(dot,hi,vld1q_s8(b+16));
                acc[j][c]=vfmaq_n_f32(acc[j][c],vcvtq_f32_s32(dot),scale[c]);
            }
        }
    }
    const float32x4_t result=vaddq_f32(a3i_horizontal4(acc[0]),a3i_horizontal4(acc[1]));
    for (int c=0; c<4; ++c) ((float *)(out+c*pitch))[0]=result[c];
}

static bool a3i_quad(const struct ggml_compute_params * p, struct ggml_tensor * dst) {
    const struct ggml_tensor * a=dst->src[0], * b=dst->src[1];
    if (!a3i_columns(p,dst) || dst->ne[1]!=4 || a->type!=GGML_TYPE_Q8_0 || a->extra ||
            b->type!=GGML_TYPE_F32 || a->ne[0]%(2*QK8_0) || !ggml_is_contiguous_rows(a) ||
            !ggml_is_contiguous_rows(b) || dst->nb[0]!=sizeof(float)) return false;
    const int64_t blocks=a->ne[0]/QK8_0;
    if (p->wsize < 4*blocks*sizeof(block_q8_0)) return false;
    int8_t * qs=p->wdata;
    ggml_half * ds=(ggml_half *)(qs+4*blocks*QK8_0);
    const ggml_from_float_t pack=type_traits_cpu[GGML_TYPE_Q8_0].from_float;
    // Column scales form one contiguous NEON load for each weight block.
    for (int64_t i=blocks*p->ith/p->nth; i<blocks*(p->ith+1)/p->nth; ++i) {
        for (int c=0; c<4; ++c) {
            const float * src=(const float *)((const char *)b->data+c*b->nb[1]);
            block_q8_0 q;
            pack(src+i*QK8_0,&q,QK8_0);
            memcpy(qs+(4*i+c)*QK8_0,q.qs,QK8_0);
            ds[4*i+c]=q.d;
        }
    }
    if (!p->ith) ggml_threadpool_chunk_set(p->threadpool,p->nth);
    ggml_barrier(p->threadpool);
    const int64_t stripes=(a->ne[1]+15)/16;
    for (int64_t s=p->ith; s<stripes; s=ggml_threadpool_chunk_add(p->threadpool,1)) {
        for (int64_t r=s*16; r<(s+1)*16 && r<a->ne[1]; ++r) {
            const block_q8_0 * row=(const block_q8_0 *)((const char *)a->data+r*a->nb[1]);
            a3i_quad_rows(row,blocks,qs,ds,(char *)dst->data+r*dst->nb[0],dst->nb[1]);
        }
    }
    return true;
}
#endif
