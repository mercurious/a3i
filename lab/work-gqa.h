// Six-worker, single-position split KV on ARM. The eight contiguous queries
// of a KV head share both reads. Keep the original thread partitions, dot
// rounding, chronological online softmax and cross-thread reduction.
#pragma once
#if defined(__aarch64__) && defined(__ARM_FEATURE_FP16_VECTOR_ARITHMETIC) && !defined(__ARM_FEATURE_SVE)

namespace a3i_gqa {
constexpr int group = 8;
constexpr int tile = 16;

// F16 keys use ggml_vec_dot_f16_f32: widen before the FMA, reduce 64
// products as four independent F32 sums, add those reductions in double.
// Share the widened key across four heads without narrowing the queries.
template<int D>
static inline void dots(const ggml_fp16_t * key, const float * const * query, float * scores) {
    for (int start = 0; start < group; start += 4) {
        double total[4] = {};
        for (int base = 0; base < D; base += 64) {
            float32x4_t sum[4][4] = {};
            for (int i = base; i < base + 64; i += 16) {
                for (int part = 0; part < 4; ++part) {
                    const auto k = vcvt_f32_f16(vld1_f16((const __fp16 *)(key + i + 4*part)));
                    for (int h = 0; h < 4; ++h) {
                        const auto q = vld1q_f32(query[start+h] + i + 4*part);
                        sum[h][part] = vfmaq_f32(sum[h][part], k, q);
                    }
                }
            }
            for (int h = 0; h < 4; ++h) {
                const auto a = vaddq_f32(sum[h][0],sum[h][2]);
                const auto b = vaddq_f32(sum[h][1],sum[h][3]);
                total[h] += vaddvq_f32(vaddq_f32(a,b));
            }
        }
        for (int h = 0; h < 4; ++h) scores[start+h] = float(total[h]);
    }
}

struct step {
    const ggml_fp16_t * value;
    float prior[group], weight[group];
};

// Delay the V arithmetic by up to 16 keys. Its order is unchanged, but a
// slab of eight output lanes stays in registers throughout this inner loop.
template<int D, bool rescale>
static inline void values(float (&out)[group][D], const step * steps, int count) {
    for (int d = 0; d < D; d += 8) {
        float32x4_t lo[group], hi[group];
        for (int h=0; h<group; ++h) {
            lo[h]=vld1q_f32(out[h]+d);
            hi[h]=vld1q_f32(out[h]+d+4);
        }
        for (int j=0; j<count; ++j) {
            const step & item=steps[j];
            const auto v=vld1q_f16((const __fp16 *)(item.value+d));
            const auto a=vcvt_f32_f16(vget_low_f16(v));
            const auto b=vcvt_f32_f16(vget_high_f16(v));
            for (int h=0; h<group; ++h) {
                if constexpr (rescale) {
                    lo[h]=vmulq_n_f32(lo[h],item.prior[h]);
                    hi[h]=vmulq_n_f32(hi[h],item.prior[h]);
                }
                lo[h]=vfmaq_n_f32(lo[h],a,item.weight[h]);
                hi[h]=vfmaq_n_f32(hi[h],b,item.weight[h]);
            }
        }
        for (int h=0; h<group; ++h) {
            vst1q_f32(out[h]+d,lo[h]);
            vst1q_f32(out[h]+d+4,hi[h]);
        }
    }
}

template<int D>
static void chunk(const ggml_tensor * dst, int64_t begin, int64_t end, float * partials, int64_t stride, float scale) {
    const auto * q=dst->src[0], * k=dst->src[1], * v=dst->src[2];
    const auto * mask=static_cast<const ggml_fp16_t *>(dst->src[3]->data);
    const auto * sinks=dst->src[4] ? static_cast<const float *>(dst->src[4]->data) : nullptr;
    for (int64_t kv=0; kv<k->ne[2]; ++kv) {
        const int64_t first=group*kv;
        const float * query[group];
        float sum[group]={}, maximum[group], out[group][D]={};
        for (int h=0; h<group; ++h) {
            query[h]=(const float *)((const char *)q->data+(first+h)*q->nb[2]);
            maximum[h]=-INFINITY;
        }
        const char * keys=(const char *)k->data+kv*k->nb[2];
        const char * data=(const char *)v->data+kv*v->nb[2];
        for (int64_t i=begin; i<end;) {
            step steps[tile];
            int count=0;
            bool rescale=false;
            for (; i<end && count<tile; ++i) {
                const float bias=GGML_CPU_FP16_TO_FP32(mask[i]);
                if (bias==-INFINITY) continue;
                step & item=steps[count++];
                item.value=(const ggml_fp16_t *)(data+i*v->nb[1]);
                float score[group];
                dots<D>((const ggml_fp16_t *)(keys+i*k->nb[1]),query,score);
                for (int h=0; h<group; ++h) {
                    const float scaled=score[h]*scale;
                    const float s=scaled+bias;
                    const bool higher=s>maximum[h];
                    const float factor=expf(higher ? maximum[h]-s : s-maximum[h]);
                    item.prior[h]=higher ? factor : 1.0f;
                    item.weight[h]=higher ? 1.0f : factor;
                    sum[h]=sum[h]*item.prior[h]+item.weight[h];
                    if (higher) maximum[h]=s;
                    rescale |= higher;
                }
            }
            if (rescale) values<D,true>(out,steps,count);
            else if (count) values<D,false>(out,steps,count);
        }
        for (int h=0; h<group; ++h) {
            if (sinks && begin==0) {
                const float s=sinks[first+h];
                if (s>maximum[h]) {
                    const float factor=expf(maximum[h]-s);
                    maximum[h]=s;
                    ggml_vec_scale_f32(D,out[h],factor);
                    sum[h]=sum[h]*factor+1.0f;
                } else {
                    sum[h]+=expf(s-maximum[h]);
                }
            }
            float * result=partials+(first+h)*stride;
            result[0]=maximum[h];
            result[1]=sum[h];
            memcpy(result+2,out[h],D*sizeof(float));
        }
    }
}

static bool grouped(const ggml_tensor * dst, int64_t begin, int64_t end, float * partials, int64_t stride) {
    const auto * q=dst->src[0], * k=dst->src[1], * v=dst->src[2], * mask=dst->src[3];
    if (k->type!=GGML_TYPE_F16 || k->ne[0]!=v->ne[0] || q->ne[2]!=group*k->ne[2] ||
            k->ne[2]!=v->ne[2] || !mask || mask->ne[2]!=1 || dst->src[5] || dst->src[6]) return false;
    float options[3];
    memcpy(options,dst->op_params,sizeof(options));
    if (options[1]!=0 || options[2]!=0) return false;
    switch (k->ne[0]) {
        case 128: chunk<128>(dst,begin,end,partials,stride,options[0]); break;
        case 256: chunk<256>(dst,begin,end,partials,stride,options[0]); break;
        default: return false;
    }
    return true;
}
} // namespace a3i_gqa
#endif
