// A4: order.cpp CPU_BACKEND MODEL CONTEXT. Built and called by order.py.
// Compare the same graph before allocation. Never run an op or load a GPU.
#include "ggml-vulkan-types.h"
#include "llama-ext.h"
#include "ggml-metal-common.h"
#include "ggml-metal-device.h"

// Only the FULL (post-allocation) matcher needs a macOS buffer identity.
// Keep that import weak on Linux; the optimizer uses STRUCTURAL exclusively.
#pragma weak ggml_metal_buffer_get_id
#include "ggml-metal-fusion.cpp"
#include "vk-order.inc"

using Nodes = std::vector<ggml_tensor *>;
using Edges = std::set<std::pair<ggml_tensor *, ggml_tensor *>>;

static void keep(void * data, ggml_tensor * src, ggml_tensor * until) {
    static_cast<Edges *>(data)->emplace(src, until);
}

// Use the same rule to compare all three orders: how often do the accesses
// of a non-view node conflict with the group so far, before any fusion?
// This is not the number of barriers either device actually executes.
static void report(const char * label, ggml_cgraph * graph, size_t deps) {
    auto ranges = ggml_mem_ranges_init(0);
    std::vector<int> ops;
    std::map<std::string, int> counts{{"gdn_cache", 0}, {"moe_reduce", 0}, {"expert_add_chain", 0}};
    ggml_tensor * prev = nullptr;
    for (int i = 0; i < graph->n_nodes; ++i) {
        auto * t = graph->nodes[i];
        if (ggml_op_is_empty(t->op)) continue;
        ops.push_back(i);
        if (!ggml_mem_ranges_check(ranges, t)) {
            counts["conflicts"]++;
            ggml_mem_ranges_reset(ranges);
        }
        ggml_mem_ranges_add(ranges, t);
        if (t->op == GGML_OP_MUL_MAT && prev && prev->op == t->op && t->src[1] == prev->src[1]) {
            counts["same_input_products"]++;
        }
        prev = t;
        counts["rms_mul_rope"] += ggml_can_fuse(graph, i, {GGML_OP_RMS_NORM, GGML_OP_MUL, GGML_OP_ROPE});
        counts["rms_mul_add_mul"] += ggml_can_fuse(graph, i, rms_norm_mul_add_mul_pattern);
        counts["id_mul"] += ggml_can_fuse(graph, i, {GGML_OP_MUL_MAT_ID, GGML_OP_MUL});
        // Count the seven adds starting at the first two expert views, not
        // overlapping seven-add windows if a residual addition follows.
        if (t->op == GGML_OP_ADD && t->src[0]->view_src && t->src[0]->view_src == t->src[1]->view_src &&
                ggml_can_fuse(graph, i, {GGML_OP_ADD, GGML_OP_ADD, GGML_OP_ADD, GGML_OP_ADD,
                                         GGML_OP_ADD, GGML_OP_ADD, GGML_OP_ADD})) {
            counts["expert_add_chain"]++;
        }
    }
    ggml_mem_ranges_free(ranges);
    // Would Metal's two structural patterns still match in this order?
    for (int i = 0; i < (int) ops.size(); ++i) {
        int len = 1;
        const auto * f = ggml_metal_fusion_next(graph, ops.data(), ops.size(), i, GGML_METAL_FUSION_STRUCTURAL, &len);
        if (!f) continue;
        if (ggml_metal_fusion_get_id(f) == GGML_METAL_FUSION_GDN_CACHE) counts["gdn_cache"]++;
        if (ggml_metal_fusion_get_id(f) == GGML_METAL_FUSION_MOE_REDUCE) counts["moe_reduce"]++;
    }
    std::cout << label << " nodes=" << graph->n_nodes << " ops=" << ops.size() << " alloc_deps=" << deps;
    for (const auto & c : counts) std::cout << ' ' << c.first << '=' << c.second;
    std::cout << '\n';
}

int main(int argc, char ** argv) {
    if (argc != 4 || !ggml_backend_load(argv[1])) return 1;
    llama_backend_init();
    GGML_ASSERT(ggml_backend_dev_count() == 1 && ggml_backend_dev_type(ggml_backend_dev_get(0)) == GGML_BACKEND_DEVICE_TYPE_CPU);
    auto mp = llama_model_default_params();
    mp.no_alloc = true;
    mp.load_mode = LLAMA_LOAD_MODE_NONE;
    mp.n_gpu_layers = 0;
    auto * model = llama_model_load_from_file(argv[2], mp);
    if (!model) return 1;
    auto cp = llama_context_default_params();
    cp.n_ctx = std::stoul(argv[3]);
    cp.n_ubatch = 512;
    cp.flash_attn_type = LLAMA_FLASH_ATTN_TYPE_ENABLED;
    auto * ctx = llama_init_from_model(model, cp);
    if (!ctx) return 1;
    auto * gf = llama_graph_reserve(ctx, 1, 1, 1);
    GGML_ASSERT(gf);
    const Nodes raw(gf->nodes, gf->nodes + gf->n_nodes);
    report("original", gf, 0);

    Edges deps;
    ggml_backend_graph_optimize_params params = {keep, nullptr, &deps};
    vulkan_order(gf, &params);
    report("vulkan", gf, deps.size());
    const Nodes vk(gf->nodes, gf->nodes + gf->n_nodes);
    std::copy(raw.begin(), raw.end(), gf->nodes);
    deps.clear();
    ggml_metal_fusion_add_alloc_deps(&deps, keep, gf);
    ggml_graph_optimize(gf);
    report("metal", gf, deps.size());

    // Indices in the original graph. Save the order and both inputs so
    // adjacency and use of the same activation can be checked offline.
    std::unordered_map<ggml_tensor *, int> ids;
    for (int i = 0; i < gf->n_nodes; ++i) ids.emplace(raw[i], i);
    std::cout << "original\tvulkan\tmetal\top\tname\tsrc0\tsrc1\tview\top_id\n";
    for (int i = 0; i < gf->n_nodes; ++i) {
        const auto * t = raw[i];
        std::cout << i << '\t' << ids.at(vk[i]) << '\t' << ids.at(gf->nodes[i]) << '\t' << ggml_op_name(t->op)
                  << '\t' << t->name;
        for (auto * s : {t->src[0], t->src[1]}) std::cout << '\t' << (ids.count(s) ? ids.at(s) : -1);
        std::cout << '\t' << ggml_op_is_empty(t->op) << '\t' << int(t->op) << '\n';
    }
    std::copy(raw.begin(), raw.end(), gf->nodes);
    llama_free(ctx);
    llama_model_free(model);
    llama_backend_free();
}
