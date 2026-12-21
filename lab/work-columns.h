// Narrow all-logit verification on the 6-thread generation pool only. The
// four prompt threads still compute the original checkpoint and its tail.
#pragma once

#ifdef A3I_MATVEC
static inline bool a3i_columns(const struct ggml_compute_params * p, const struct ggml_tensor * dst) {
    return !p->use_ref && p->nth == 6 && dst->ne[1] >= 2 && dst->ne[1] <= 4 &&
           dst->ne[2] == 1 && dst->ne[3] == 1;
}

// A weight block feeds up to four positions. Keeping the even and odd
// sums separate makes each output round as in ggml_vec_dot_q8_0_q8_0.
static inline __attribute__((always_inline)) void a3i_q8_columns(int n, int64_t blocks,
        const char * x, size_t stride, const char * y, size_t step, char * dst, size_t pitch,
        int64_t first, int64_t end) {
    for (int64_t r = first; r < end; ++r) {
        const block_q8_0 * a = (const block_q8_0 *) (x + r*stride);
        float32x4_t acc[4][2] = {0};
        for (int64_t i = 0; i < blocks; i += 2) {
            for (int j = 0; j < 2; ++j) {
                const int8x16_t lo = vld1q_s8(a[i+j].qs);
                const int8x16_t hi = vld1q_s8(a[i+j].qs + 16);
                const float d = a3i_q8_scale(&a[i+j]);
                for (int c = 0; c < n; ++c) {
                    const block_q8_0 * b = (const block_q8_0 *)(y + c*step) + i+j;
                    int32x4_t dot = vdotq_s32(vdupq_n_s32(0), lo, vld1q_s8(b->qs));
                    dot = vdotq_s32(dot, hi, vld1q_s8(b->qs + 16));
                    acc[c][j] = vfmaq_n_f32(acc[c][j], vcvtq_f32_s32(dot), d*a3i_q8_scale(b));
                }
            }
        }
        for (int c = 0; c < n; ++c) {
            ((float *)(dst + c*pitch))[r] = vaddvq_f32(acc[c][0]) + vaddvq_f32(acc[c][1]);
        }
    }
}
#else
#define a3i_columns(p, dst) false
#endif
