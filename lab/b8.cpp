// b8.py supplies an archived prefix and fixed continuation, then (width, count, threads)
// requests. Restore the same sequence before each request. No sampler or draft.
#include "llama.h"
#include "ggml-backend.h"

#include <algorithm>
#include <cmath>
#include <cstdlib>
#include <cstdio>
#include <cstring>
#include <vector>

static int top(const float * logits, int n) {
    return int(std::max_element(logits, logits + n) - logits);
}

#include "workdrift.h"

int main(int argc, char ** argv) {
    if (argc != 5 && argc != 8) return 2;
    const int prefix = argc == 8 ? std::atoi(argv[5]) : 96;
    const int capacity = argc == 8 ? std::atoi(argv[6]) : 8192;
    const int split = argc == 8 ? std::atoi(argv[7]) : 0;
    constexpr int length = 16;
    const bool boundary = strcmp(argv[4], "boundary") == 0;
    const int prompt = prefix - (boundary ? 32 : 0);
    if (prompt < 1 || prefix > 4096 || capacity < prefix + length || capacity > 65536 ||
            split < 0 || split >= prompt) return 2;
    const bool gpu = strcmp(argv[3], "gpu") == 0;
    const bool placement = strcmp(argv[4], "layout") == 0;
    const bool triple = strcmp(argv[4], "rollback3") == 0;
    const bool rollback = triple || strcmp(argv[4], "rollback") == 0;
    const bool rewind = strcmp(argv[4], "rewind") == 0 || rollback;
    const bool locate = strcmp(argv[4], "locate") == 0;
    const int verification = rollback && !triple ? 3 : 4;
    work_drift drift;
    ggml_backend_load_all_from_path(argv[1]);
    llama_backend_init();
    auto mp = llama_model_default_params();
    mp.n_gpu_layers = gpu ? -1 : 0;
    mp.load_mode = LLAMA_LOAD_MODE_NONE;
    auto * model = llama_model_load_from_file(argv[2], mp);
    if (!model) return 1;
    const int vocab = llama_vocab_n_tokens(llama_model_get_vocab(model));
    auto cp = llama_context_default_params();
    cp.n_ctx = capacity;
    cp.n_outputs_max = cp.n_outputs_max_per_seq = length;
    cp.n_batch = cp.n_ubatch = gpu ? 512 : 4096;
    cp.n_threads = 6;
    cp.n_threads_batch = 4;
    if (rewind) cp.n_rs_seq = verification - 1;
    cp.flash_attn_type = LLAMA_FLASH_ATTN_TYPE_ENABLED;
    cp.op_offload = true;
    cp.kv_unified = false;
    if (locate) {
        cp.cb_eval = work_drift::tap;
        cp.cb_eval_user_data = &drift;
    }
    auto * ctx = llama_init_from_model(model, cp);
    if (!ctx) return 1;
    auto * batch = llama_batch_ext_init(ctx);
    std::vector<llama_token> tokens(prefix + length);
    for (auto & id : tokens) {
        if (scanf("%d", &id) != 1 || id < 0 || id >= vocab) return 2;
    }
    auto decode = [&](int pos, int n, bool all) {
        llama_batch_ext_clear(batch);
        for (int j = 0; j < n; ++j) {
            const llama_pos at = pos + j;
            GGML_ASSERT(llama_batch_ext_add_token(batch, 0, tokens[at]) == j);
            GGML_ASSERT(llama_batch_ext_set_pos(batch, j, &at));
            GGML_ASSERT(llama_batch_ext_set_output_logits(batch, j, all || (j == n - 1 && pos+n >= prompt)));
        }
        GGML_ASSERT(llama_process(ctx, LLAMA_PROCESS_TYPE_DECODE, batch) == 0);
        llama_synchronize(ctx);
    };
    // The router stops before its checkpoint tail. With a recurrent
    // model the same ids in a single wide prompt can change the logits.
    if (split) decode(0, split, false);
    decode(split, prompt - split, false);
    for (int i = prompt; i < prefix; ++i) {
        GGML_ASSERT(top(llama_get_logits_ith(ctx,-1),vocab) == tokens[i]);
        decode(i,1,true);
    }
    const int first = top(llama_get_logits_ith(ctx, -1), vocab);
    std::vector<uint8_t> checkpoint(llama_state_seq_get_size(ctx, 0));
    GGML_ASSERT(!checkpoint.empty());
    GGML_ASSERT(llama_state_seq_get_data(ctx, checkpoint.data(), checkpoint.size(), 0) == checkpoint.size());
    printf("ready %d %zu %d\n", vocab, checkpoint.size(), first);
    fflush(stdout);

    const auto restore = [&](const std::vector<uint8_t> & state) {
        llama_memory_clear(llama_get_memory(ctx), false);
        GGML_ASSERT(llama_state_seq_set_data(ctx, state.data(), state.size(), 0) == state.size());
        llama_synchronize(ctx);
    };

    if (locate || rollback) llama_set_n_threads(ctx, cp.n_threads, cp.n_threads);
    if (locate) drift.inspect(ctx, tokens, prefix, vocab, checkpoint, decode, restore);

    if (rewind) {
        // Compare every admissible trim, live vs restored. For the Qwen4
        // verifier also compare with one serial pass per retained token.
        GGML_ASSERT(!gpu && llama_n_rs_seq(ctx) == uint32_t(verification - 1));
        auto mem = llama_get_memory(ctx);
        std::vector<float> logits(vocab), serial(rollback ? vocab : 0);
        std::vector<uint8_t> saved;
        for (int trim = 0; trim <= verification; ++trim) {
            const int keep = prefix + verification - trim;
            if (rollback && trim < verification) {
                restore(checkpoint);
                for (int pos = prefix; pos < keep; ++pos) decode(pos, 1, true);
                const auto held = tokens[keep];
                tokens[keep] = tokens[prefix + 9];
                decode(keep, 1, true);
                tokens[keep] = held;
                std::copy_n(llama_get_logits_ith(ctx, -1), vocab, serial.data());
            }
            for (int disk = 0; disk < 2; ++disk) {
                if (disk) {
                    restore(saved);
                } else {
                    restore(checkpoint);
                    decode(prefix, verification, true);
                    if (trim == 0) {
                        saved.resize(llama_state_seq_get_size(ctx, 0));
                        GGML_ASSERT(llama_state_seq_get_data(ctx, saved.data(), saved.size(), 0) == saved.size());
                    }
                }
                GGML_ASSERT(llama_memory_seq_pos_max(mem, 0) == prefix + verification - 1);
                const bool ok = llama_memory_seq_rm(mem, 0, keep, -1);
                GGML_ASSERT(ok == (trim < verification));
                GGML_ASSERT(llama_memory_seq_pos_max(mem, 0) == (ok ? keep-1 : prefix + verification - 1));
                if (!ok) continue;
                if (trim) GGML_ASSERT(!llama_memory_seq_rm(mem, 0, keep-1, -1));
                const auto held = tokens[keep];
                tokens[keep] = tokens[prefix+9];
                decode(keep, 1, true);
                tokens[keep] = held;
                const float * next = llama_get_logits_ith(ctx, -1);
                GGML_ASSERT(next && llama_memory_seq_pos_max(mem, 0) == keep);
                if (!disk) {
                    std::copy_n(next, vocab, logits.data());
                } else {
                    for (int j = 0; j < vocab; ++j) GGML_ASSERT(std::isfinite(next[j]));
                    GGML_ASSERT(memcmp(next, logits.data(), vocab*sizeof(float)) == 0);
                    printf("matched %d %d %d\n", trim, vocab, top(next, vocab));
                    if (rollback) {
                        double peak = 0;
                        for (int j = 0; j < vocab; ++j) peak = std::max(peak, std::abs(double(next[j]) - serial[j]));
                        printf("serial %d %d %d %.9g\n", trim, top(serial.data(),vocab),
                                int(!memcmp(next, serial.data(), vocab*sizeof(float))), peak);
                    }
                }
            }
        }
        restore(checkpoint);
        decode(prefix, verification+1, true);
        GGML_ASSERT(!llama_memory_seq_rm(mem, 0, prefix+verification, -1));
        saved.resize(llama_state_seq_get_size(ctx, 0));
        GGML_ASSERT(llama_state_seq_get_data(ctx, saved.data(), saved.size(), 0) == saved.size());
        restore(saved);
        GGML_ASSERT(!llama_memory_seq_rm(mem, 0, prefix+verification, -1));
        printf("bounds live restored single-use wide\n");
        fflush(stdout);
    }

    std::vector<float> reference(placement || rewind ? 0 : length * vocab);
    bool have_ref = false;
    int width, count, threads;
    while (!rewind && scanf("%d %d %d", &width, &count, &threads) == 3) {
        GGML_ASSERT(threads == 4 || (threads == 6 && !gpu && width >= 2 && width <= 4));
        llama_set_n_threads(ctx, cp.n_threads, threads);
        GGML_ASSERT(width > 0 && width <= length && count >= width && count <= length && count % width == 0);
        GGML_ASSERT(placement || have_ref || (width == 1 && count == length));
        auto mem = llama_get_memory(ctx);
        restore(checkpoint);
        GGML_ASSERT(llama_memory_seq_pos_max(mem, 0) == prefix - 1);
        if (placement) fprintf(stderr, "\nverify width %d\n", width);
        for (int i = 0; i < count; i += width) {
            const float * rows[length];
            const int64_t start = ggml_time_us();
            decode(prefix + i, width, true);
            for (int j = 0; j < width; ++j) {
                rows[j] = llama_get_logits_ith(ctx, j);
                GGML_ASSERT(rows[j]);
            }
            const int64_t end = ggml_time_us();
            GGML_ASSERT(llama_memory_seq_pos_max(mem, 0) == prefix + i + width - 1);
            printf("pass %d %d %lld\n", i, width, (long long) (end - start));
            for (int j = 0; j < width; ++j) {
                const float * cur = rows[j];
                const int best = top(cur, vocab);
                if (placement) continue;
                float * ref = reference.data() + (i + j) * vocab;
                if (!have_ref) std::copy_n(cur, vocab, ref);
                const int want = top(ref, vocab);
                double sq = 0.0, max_abs = 0.0;
                for (int k = 0; k < vocab; ++k) {
                    GGML_ASSERT(std::isfinite(cur[k]));
                    const double diff = double(cur[k]) - ref[k];
                    sq += diff * diff;
                    max_abs = std::max(max_abs, std::abs(diff));
                }
                printf("logits %d %d %d %.8g %.8g %.8g %.8g\n", i+j, best, want, ref[want] - ref[best],
                       cur[best] - cur[want], std::sqrt(sq / vocab), max_abs);
            }
        }
        have_ref = true;
        printf("end %d %d\n", width, count);
        fflush(stdout);
    }
    llama_batch_ext_free(batch);
    llama_free(ctx);
    llama_model_free(model);
    llama_backend_free();
    return 0;
}
