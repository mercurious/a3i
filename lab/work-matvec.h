// Single-column ARM products on the original GGUF rows. No persistent copy,
// alternate cache format or change to the order of floating point additions.
#pragma once

#if defined(__AARCH64EL__) && defined(__ARM_FEATURE_DOTPROD) && !defined(__ARM_FEATURE_MATMUL_INT8) && !defined(__ARM_FEATURE_SVE)
#include <arm_neon.h>
#define A3I_MATVEC

static inline float32x4_t a3i_bf16x4(const char * p) {
    uint16x4_t bits;
    memcpy(&bits, p, sizeof(bits));
    return vreinterpretq_f32_u32(vshlq_n_u32(vmovl_u16(bits), 16));
}

// ggml_vec_dot_bf16 forms a float product, then adds it to one double
// accumulator in input order. Vectorize across outputs, not across that sum.
static inline void a3i_bf16_eight(int64_t k, float * dst,
        const char * x, size_t stride, const char * y) {
    float64x2_t acc[4] = {0};
    for (int64_t i = 0; i < k; i += 4) {
        const float32x4_t input = a3i_bf16x4(y + 2*i);
#if defined(__clang__)
#pragma clang loop unroll(full)
#endif
        for (int p = 0; p < 4; ++p) {
            const char * pair = x + 2*p*stride + 2*i;
            const float32x4_t a = vmulq_f32(a3i_bf16x4(pair), input);
            const float32x4_t b = vmulq_f32(a3i_bf16x4(pair + stride), input);
            const float32x4x2_t ab = vzipq_f32(a, b);
            acc[p] = vaddq_f64(acc[p], vcvt_f64_f32(vget_low_f32(ab.val[0])));
            acc[p] = vaddq_f64(acc[p], vcvt_high_f64_f32(ab.val[0]));
            acc[p] = vaddq_f64(acc[p], vcvt_f64_f32(vget_low_f32(ab.val[1])));
            acc[p] = vaddq_f64(acc[p], vcvt_high_f64_f32(ab.val[1]));
        }
    }
    for (int p = 0; p < 4; ++p) {
        vst1_f32(dst + 2*p, vcvt_f32_f64(acc[p]));
    }
}

static inline float a3i_q8_scale(const block_q8_0 * q) {
    __fp16 d;
    memcpy(&d, &q->d, sizeof(d));
    return (float) d;
}

// Keep the two partial sums per output and the original pairwise reduction.
// One activation load and conversion serve four independent rows.
static inline void a3i_q8_four(int64_t k, float * dst,
        const char * x, size_t stride, const block_q8_0 * y) {
    float32x4_t acc[4][2] = {0};
    for (int64_t i = 0; i < k/QK8_0; i += 2) {
#if defined(__clang__)
#pragma clang loop unroll(full)
#endif
        for (int j = 0; j < 2; ++j) {
            const int8x16_t lo = vld1q_s8(y[i+j].qs);
            const int8x16_t hi = vld1q_s8(y[i+j].qs + 16);
            const float d = a3i_q8_scale(&y[i+j]);
#if defined(__clang__)
#pragma clang loop unroll(full)
#endif
            for (int r = 0; r < 4; ++r) {
                const block_q8_0 * w = (const block_q8_0 *)(x + r*stride) + i+j;
                int32x4_t dot = vdotq_s32(vdupq_n_s32(0), vld1q_s8(w->qs), lo);
                dot = vdotq_s32(dot, vld1q_s8(w->qs + 16), hi);
                acc[r][j] = vfmaq_n_f32(acc[r][j], vcvtq_f32_s32(dot), a3i_q8_scale(w)*d);
            }
        }
    }
    for (int r = 0; r < 4; ++r) {
        dst[r] = vaddvq_f32(acc[r][0]) + vaddvq_f32(acc[r][1]);
    }
}
#endif
