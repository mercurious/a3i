// Diagnostic only. Compare the first token, NOT a whole activation whose
// later rows differ by definition. The observer can split a graph; require
// every resulting first-row logit to match an unobserved pass at that width.
#pragma once
#include <map>
#include <string>

struct work_drift {
    int width = 0;
    std::map<std::string, std::vector<float>> reference;
    std::map<std::string, unsigned> seen;
    std::vector<float> scratch, interleaved;

    static bool tap(ggml_tensor * t, bool ask, void * context) {
        auto & self = *static_cast<work_drift *>(context);
        const int w = self.width;
        if (ask) {
            if (!w || t->type != GGML_TYPE_F32 || !ggml_is_contiguous(t)) return false;
            switch (t->op) {
                case GGML_OP_GET_ROWS:
                    return !strcmp(t->name, "node_0") || !strcmp(t->name, "model.input_embed");
                case GGML_OP_DSV4_HC_PRE:
                case GGML_OP_DSV4_HC_POST:
                case GGML_OP_DSV4_HC_COMB:
                case GGML_OP_MUL_MAT:
                case GGML_OP_MUL_MAT_ID:
                case GGML_OP_GATED_DELTA_NET:
                case GGML_OP_FLASH_ATTN_EXT:
                case GGML_OP_SSM_CONV:
                case GGML_OP_GLU:
                case GGML_OP_ADD:
                case GGML_OP_UNARY:
                case GGML_OP_MUL:
                    return true;
                default: return false;
            }
        }
        // The delta operator appends an entire state after the output rows.
        int64_t n = ggml_nelements(t) / w;
        if (t->op == GGML_OP_GATED_DELTA_NET) n = t->src[2]->ne[0] * t->src[2]->ne[1];
        GGML_ASSERT(n > 0 && n <= 248320);
        std::string key = std::string(ggml_op_name(t->op)) + ":" + t->name;
        if (t->op == GGML_OP_MUL_MAT || t->op == GGML_OP_MUL_MAT_ID) {
            key += std::string(":") + ggml_type_name(t->src[0]->type);
        }
        key += ":" + std::to_string(self.seen[key]++);
        auto & ref = self.reference[key];
        auto & dest = w == 1 ? ref : self.scratch;
        dest.resize(n);
        if (t->op == GGML_OP_MUL_MAT && t->ne[2] > 1) {
            // The PLE depthwise convolution is [1,tokens,channels,1]
            // before its permutation. A prefix here compares different tokens.
            GGML_ASSERT(t->ne[0]==1 && t->ne[1]==w && t->ne[2]==n);
            self.interleaved.resize(n*w);
            ggml_backend_tensor_get(t, self.interleaved.data(), 0, n*w*sizeof(float));
            for (int64_t i=0; i<n; ++i) dest[i]=self.interleaved[i*w];
        } else {
            ggml_backend_tensor_get(t, dest.data(), 0, n*sizeof(float));
        }
        if (w==1) return true;
        if (ref.size() != dest.size()) {
            fprintf(stderr,"unpaired %d %zu %zu %s\n",w,ref.size(),dest.size(),key.c_str());
            return true;
        }
        double max_abs=0, sum=0;
        int changed=0;
        for (size_t i=0; i<ref.size(); i++) {
            const double diff = double(dest[i])-ref[i];
            GGML_ASSERT(std::isfinite(diff));
            changed += diff!=0;
            sum += diff*diff;
            max_abs = std::max(max_abs, std::abs(diff));
        }
        fprintf(stderr,"drift %d %zu %d %.9g %.9g %s\n",w,ref.size(),changed,max_abs,std::sqrt(sum/ref.size()),key.c_str());
        return true;
    }

    template<class Decode, class Restore>
    void inspect(llama_context * ctx, std::vector<llama_token> & tokens, int prefix, int vocab,
                 const std::vector<uint8_t> & checkpoint, Decode decode, Restore restore) {
        std::vector<float> normal(vocab);
        const llama_token original[] = { tokens[prefix+1], tokens[prefix+2], tokens[prefix+3] };
        for (int n : {1,2,4}) {
            restore(checkpoint);
            decode(prefix,n,true);
            std::copy_n(llama_get_logits_ith(ctx,0),vocab,normal.data());
            seen.clear();
            restore(checkpoint);
            width=n;
            decode(prefix,n,true);
            width=0;
            const bool observer = memcmp(normal.data(), llama_get_logits_ith(ctx,0), vocab*sizeof(float)) == 0;
            bool causal=true;
            if (n>1) {
                for (int i=1; i<n; ++i) {
                    tokens[prefix+i] = tokens[tokens.size()-i];
                    GGML_ASSERT(tokens[prefix+i]!=original[i-1]);
                }
                restore(checkpoint);
                decode(prefix,n,true);
                causal = memcmp(normal.data(), llama_get_logits_ith(ctx,0), vocab*sizeof(float)) == 0;
                std::copy_n(original,3,tokens.begin()+prefix+1);
            }
            printf("first %d %d %d %d\n", n, top(normal.data(),vocab), int(observer), int(causal));
            fflush(stdout);
        }
    }
};
