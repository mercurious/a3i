// In a single-token expert product, each selected slot already identifies
// exactly one output column. Do not group all possible experts or keep a
// separate work queue for each of them. Preserve the caller's scale pass.
#pragma once

#if defined(__AARCH64EL__) && defined(__ARM_FEATURE_DOTPROD) && !defined(__ARM_FEATURE_MATMUL_INT8)
#define A3I_DIRECT_ROUTES
static bool a3i_direct_routes(const struct ggml_compute_params * params, struct ggml_tensor * dst) {
    const struct ggml_tensor * w = dst->src[0];
    const struct ggml_tensor * x = dst->src[1];
    const struct ggml_tensor * ids = dst->src[2];
    if (params->use_ref || ids->ne[1] != 1 || x->type != GGML_TYPE_F32 ||
            (w->type != GGML_TYPE_Q4_K && w->type != GGML_TYPE_Q5_K && w->type != GGML_TYPE_Q6_K)) {
        return false;
    }
    const int ith = params->ith, nth = params->nth;
    const int64_t k = w->ne[0], m = w->ne[1], blocks = k / QK_K;
    const int64_t rows = m * ids->ne[0];
    const int grain = 64;
    const int64_t chunks = (rows + grain-1) / grain;
    if (chunks > INT_MAX - nth) {
        return false;
    }
    block_q8_K * y = params->wdata;
    // Split the *whole* set of active input blocks, not each 512-element
    // vector separately. The latter gives only two workers any conversion.
    const int64_t total = blocks * x->ne[1];
    for (int64_t i = ith*total/nth; i < (ith+1)*total/nth;) {
        const int64_t col = i/blocks, offset = i%blocks;
        const int64_t n = MIN(blocks-offset, (ith+1)*total/nth-i);
        const float * src = (const float *)((const char *)x->data + col*x->nb[1]);
        quantize_row_q8_K(src + offset*QK_K, y + i, n*QK_K);
        i += n;
    }
    if (ith == 0) {
        ggml_threadpool_chunk_set(params->threadpool, nth);
    }
    ggml_barrier(params->threadpool);
    const ggml_vec_dot_t dot = type_traits_cpu[w->type].vec_dot;
    for (int chunk = ith; chunk < chunks; chunk = ggml_threadpool_chunk_add(params->threadpool, 1)) {
        const int64_t end = MIN(rows, (int64_t)(chunk+1)*grain);
        for (int64_t i = (int64_t)chunk*grain; i < end;) {
            const int64_t slot = i/m, start = i%m;
            const int64_t count = MIN(m-start, end-i);
            const int32_t expert = *(const int32_t *)((const char *)ids->data + slot*ids->nb[0]);
            float * out = (float *)((char *)dst->data + slot*dst->nb[1]) + start;
            if (expert == -1) {
                memset(out, 0, count*sizeof(float));
            } else {
                assert(expert >= 0 && expert < w->ne[2]);
                const char * bank = (const char *)w->data + expert*w->nb[2] + start*w->nb[1];
                const block_q8_K * input = y + (slot % x->ne[1])*blocks;
                for (int64_t j = 0; j < count; ++j) {
                    dot(k, out+j, 0, bank+j*w->nb[1], 0, input, 0, 1);
                }
            }
            i += count;
        }
        if (nth >= chunks) break;
    }
    return true;
}
#endif
