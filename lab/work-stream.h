// An alternative to four competing Q8_0 row streams. Keep the assigned
// chunk sequential, widen activation scales once, and look ahead 64 blocks
// (2,176 bytes, about 145 ns at 15 GB/s per worker) inside that same chunk.
#pragma once

static void a3i_stream_q8(int blocks, int64_t rows, float * out,
        const block_q8_0 * weights, const block_q8_0 * y) {
    float scale[256];
    for (int i = 0; i < blocks; ++i) {
        scale[i] = a3i_q8_scale(y+i);
    }
    for (int64_t row = 0; row < rows; ++row) {
        const block_q8_0 * w = weights + row*blocks;
        const block_q8_0 * look = (rows-row-1)*blocks >= 64 ? w+64 : w;
        float32x4_t even = vdupq_n_f32(0.0f);
        float32x4_t odd  = vdupq_n_f32(0.0f);
        for (int i = 0; i < blocks; i += 4) {
            __builtin_prefetch(look + i, 0, 3);
#if defined(__clang__)
#pragma clang loop unroll(full)
#endif
            for (int j = 0; j < 4; ++j) {
                const int8_t * q = w[i+j].qs;
                const int8_t * a = y[i+j].qs;
                int32x4_t d = vdotq_s32(vdupq_n_s32(0), vld1q_s8(q), vld1q_s8(a));
                d = vdotq_s32(d, vld1q_s8(q+16), vld1q_s8(a+16));
                float multiplier = a3i_q8_scale(&w[i+j])*scale[i+j];
                if (j & 1) {
                    odd = vfmaq_n_f32(odd, vcvtq_f32_s32(d), multiplier);
                } else {
                    even = vfmaq_n_f32(even, vcvtq_f32_s32(d), multiplier);
                }
            }
        }
        out[row] = vaddvq_f32(even) + vaddvq_f32(odd);
    }
}
