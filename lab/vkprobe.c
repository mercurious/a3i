// vkprobe: GPU-contention instruments for Honeykrisp (a3i lab).
//
//   vkprobe probe <hz>
//       Stand-in for a compositor: one tiny compute dispatch per period on a
//       default (MEDIUM) priority queue. Measures submit -> fence latency.
//       Runs until SIGINT/SIGTERM, then prints one JSON line.
//
//   vkprobe load <iters> <groups> <dispatches_per_submit> <inflight> <low|medium> [sleep_us]
//       Stand-in for an inference engine: back-to-back submits of calibrated
//       cost. Runs until SIGINT/SIGTERM, then prints one JSON line with the
//       achieved submit rate and per-submit wall time.
//       sleep_us: idle gap after each completed submit (duty-cycle experiments).
//
//   vkprobe vsync <iters> <groups> <offset_us> <window_us>
//       Phase-locked load: in every refresh interval, starting offset_us after the
//       vblank, run serial submits only while they fit inside window_us. Tests
//       whether compute can live in the slack the compositor leaves each refresh.
//       Display timing comes from wlvsync (apple-drm rejects DRM_IOCTL_WAIT_VBLANK).
//
//   vkprobe round <iters> <max_groups> [rows] [reps]
//       The workgroups the GPU runs at a time: one dispatch of n x rows workgroups a
//       submission, n = 1 .. max_groups, each workgroup the same work, the shortest of
//       reps (5) submissions each. Prints one JSON line. The time stays flat while the
//       dispatch fits one round and steps up when it needs another. VKPROBE_SPV with
//       burn.comp built at another local size (glslc -DLOCAL=16) says whether a round
//       is counted in workgroups or in invocations.
#define _GNU_SOURCE
#include <math.h>
#include <signal.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <vulkan/vulkan.h>

#include "wlvsync.h"

#define CHECK(x)                                                              \
    do {                                                                      \
        VkResult r_ = (x);                                                    \
        if (r_ != VK_SUCCESS) {                                               \
            fprintf(stderr, "%s:%d: %s -> %d\n", __FILE__, __LINE__, #x, r_); \
            exit(1);                                                          \
        }                                                                     \
    } while (0)

#define MAX_INFLIGHT 16
#define MAX_SAMPLES (1u << 20)

static volatile sig_atomic_t g_stop;
static void on_sig(int s) { (void)s; g_stop = 1; }

static double now_ms(void) {
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return ts.tv_sec * 1e3 + ts.tv_nsec / 1e6;
}

static int cmp_f(const void *a, const void *b) {
    float x = *(const float *)a, y = *(const float *)b;
    return (x > y) - (x < y);
}

static float pct(const float *sorted, uint32_t n, double p) {
    if (!n) return 0;
    uint32_t i = (uint32_t)(p * (n - 1) + 0.5);
    return sorted[i];
}

static uint32_t *read_spv(const char *path, size_t *bytes) {
    FILE *f = fopen(path, "rb");
    if (!f) { perror(path); exit(1); }
    fseek(f, 0, SEEK_END);
    *bytes = (size_t)ftell(f);
    fseek(f, 0, SEEK_SET);
    uint32_t *buf = malloc(*bytes);
    if (fread(buf, 1, *bytes, f) != *bytes) { perror("fread"); exit(1); }
    fclose(f);
    return buf;
}

struct gpu {
    VkDevice dev;
    VkQueue queue;
    VkPipeline pipe;
    VkPipelineLayout layout;
    VkDescriptorSet set;
    VkCommandPool pool;
};

static void gpu_init(struct gpu *g, uint32_t groups, int low_priority, const char *spv_path) {
    VkApplicationInfo app = {.sType = VK_STRUCTURE_TYPE_APPLICATION_INFO, .apiVersion = VK_API_VERSION_1_2};
    VkInstanceCreateInfo ici = {.sType = VK_STRUCTURE_TYPE_INSTANCE_CREATE_INFO, .pApplicationInfo = &app};
    VkInstance inst;
    CHECK(vkCreateInstance(&ici, NULL, &inst));

    VkPhysicalDevice pds[8];
    uint32_t npd = 8;
    vkEnumeratePhysicalDevices(inst, &npd, pds);
    VkPhysicalDevice pd = VK_NULL_HANDLE;
    for (uint32_t i = 0; i < npd; i++) {
        VkPhysicalDeviceProperties p;
        vkGetPhysicalDeviceProperties(pds[i], &p);
        if (p.deviceType != VK_PHYSICAL_DEVICE_TYPE_CPU) {
            pd = pds[i];
            fprintf(stderr, "vkprobe: device %s\n", p.deviceName);
            break;
        }
    }
    if (!pd) { fprintf(stderr, "no hardware Vulkan device\n"); exit(1); }

    VkQueueFamilyProperties qf[8];
    uint32_t nqf = 8, fam = UINT32_MAX;
    vkGetPhysicalDeviceQueueFamilyProperties(pd, &nqf, qf);
    for (uint32_t i = 0; i < nqf; i++)
        if (qf[i].queueFlags & VK_QUEUE_COMPUTE_BIT) { fam = i; break; }
    if (fam == UINT32_MAX) { fprintf(stderr, "no compute queue\n"); exit(1); }

    float qprio = 1.0f;
    VkDeviceQueueGlobalPriorityCreateInfoKHR gp = {
        .sType = VK_STRUCTURE_TYPE_DEVICE_QUEUE_GLOBAL_PRIORITY_CREATE_INFO_KHR,
        .globalPriority = VK_QUEUE_GLOBAL_PRIORITY_LOW_KHR,
    };
    VkDeviceQueueCreateInfo qci = {
        .sType = VK_STRUCTURE_TYPE_DEVICE_QUEUE_CREATE_INFO,
        .pNext = low_priority ? &gp : NULL,
        .queueFamilyIndex = fam,
        .queueCount = 1,
        .pQueuePriorities = &qprio,
    };
    const char *exts[] = {VK_KHR_GLOBAL_PRIORITY_EXTENSION_NAME};
    VkDeviceCreateInfo dci = {
        .sType = VK_STRUCTURE_TYPE_DEVICE_CREATE_INFO,
        .queueCreateInfoCount = 1,
        .pQueueCreateInfos = &qci,
        .enabledExtensionCount = low_priority ? 1 : 0,
        .ppEnabledExtensionNames = exts,
    };
    CHECK(vkCreateDevice(pd, &dci, NULL, &g->dev));
    vkGetDeviceQueue(g->dev, fam, 0, &g->queue);

    VkDeviceSize size = (VkDeviceSize)groups * 1024 * sizeof(float);  // burn.comp at a local size up to 1024
    VkBufferCreateInfo bci = {
        .sType = VK_STRUCTURE_TYPE_BUFFER_CREATE_INFO,
        .size = size,
        .usage = VK_BUFFER_USAGE_STORAGE_BUFFER_BIT,
    };
    VkBuffer buf;
    CHECK(vkCreateBuffer(g->dev, &bci, NULL, &buf));
    VkMemoryRequirements mr;
    vkGetBufferMemoryRequirements(g->dev, buf, &mr);
    VkPhysicalDeviceMemoryProperties mp;
    vkGetPhysicalDeviceMemoryProperties(pd, &mp);
    uint32_t mt = UINT32_MAX;
    for (uint32_t i = 0; i < mp.memoryTypeCount; i++)
        if ((mr.memoryTypeBits & (1u << i)) &&
            (mp.memoryTypes[i].propertyFlags & VK_MEMORY_PROPERTY_HOST_VISIBLE_BIT)) { mt = i; break; }
    if (mt == UINT32_MAX) { fprintf(stderr, "no host-visible memory type\n"); exit(1); }
    VkMemoryAllocateInfo mai = {
        .sType = VK_STRUCTURE_TYPE_MEMORY_ALLOCATE_INFO,
        .allocationSize = mr.size,
        .memoryTypeIndex = mt,
    };
    VkDeviceMemory mem;
    CHECK(vkAllocateMemory(g->dev, &mai, NULL, &mem));
    CHECK(vkBindBufferMemory(g->dev, buf, mem, 0));
    void *map;
    CHECK(vkMapMemory(g->dev, mem, 0, size, 0, &map));
    memset(map, 0, size);

    VkDescriptorSetLayoutBinding b = {
        .binding = 0,
        .descriptorType = VK_DESCRIPTOR_TYPE_STORAGE_BUFFER,
        .descriptorCount = 1,
        .stageFlags = VK_SHADER_STAGE_COMPUTE_BIT,
    };
    VkDescriptorSetLayoutCreateInfo dlci = {
        .sType = VK_STRUCTURE_TYPE_DESCRIPTOR_SET_LAYOUT_CREATE_INFO,
        .bindingCount = 1,
        .pBindings = &b,
    };
    VkDescriptorSetLayout dsl;
    CHECK(vkCreateDescriptorSetLayout(g->dev, &dlci, NULL, &dsl));
    VkPushConstantRange pcr = {.stageFlags = VK_SHADER_STAGE_COMPUTE_BIT, .size = 4};
    VkPipelineLayoutCreateInfo plci = {
        .sType = VK_STRUCTURE_TYPE_PIPELINE_LAYOUT_CREATE_INFO,
        .setLayoutCount = 1,
        .pSetLayouts = &dsl,
        .pushConstantRangeCount = 1,
        .pPushConstantRanges = &pcr,
    };
    CHECK(vkCreatePipelineLayout(g->dev, &plci, NULL, &g->layout));

    size_t spv_bytes;
    uint32_t *spv = read_spv(spv_path, &spv_bytes);
    VkShaderModuleCreateInfo smci = {
        .sType = VK_STRUCTURE_TYPE_SHADER_MODULE_CREATE_INFO,
        .codeSize = spv_bytes,
        .pCode = spv,
    };
    VkShaderModule sm;
    CHECK(vkCreateShaderModule(g->dev, &smci, NULL, &sm));
    VkComputePipelineCreateInfo cpci = {
        .sType = VK_STRUCTURE_TYPE_COMPUTE_PIPELINE_CREATE_INFO,
        .stage = {
            .sType = VK_STRUCTURE_TYPE_PIPELINE_SHADER_STAGE_CREATE_INFO,
            .stage = VK_SHADER_STAGE_COMPUTE_BIT,
            .module = sm,
            .pName = "main",
        },
        .layout = g->layout,
    };
    CHECK(vkCreateComputePipelines(g->dev, VK_NULL_HANDLE, 1, &cpci, NULL, &g->pipe));
    free(spv);

    VkDescriptorPoolSize dps = {.type = VK_DESCRIPTOR_TYPE_STORAGE_BUFFER, .descriptorCount = 1};
    VkDescriptorPoolCreateInfo dpci = {
        .sType = VK_STRUCTURE_TYPE_DESCRIPTOR_POOL_CREATE_INFO,
        .maxSets = 1,
        .poolSizeCount = 1,
        .pPoolSizes = &dps,
    };
    VkDescriptorPool dp;
    CHECK(vkCreateDescriptorPool(g->dev, &dpci, NULL, &dp));
    VkDescriptorSetAllocateInfo dsai = {
        .sType = VK_STRUCTURE_TYPE_DESCRIPTOR_SET_ALLOCATE_INFO,
        .descriptorPool = dp,
        .descriptorSetCount = 1,
        .pSetLayouts = &dsl,
    };
    CHECK(vkAllocateDescriptorSets(g->dev, &dsai, &g->set));
    VkDescriptorBufferInfo dbi = {.buffer = buf, .range = VK_WHOLE_SIZE};
    VkWriteDescriptorSet w = {
        .sType = VK_STRUCTURE_TYPE_WRITE_DESCRIPTOR_SET,
        .dstSet = g->set,
        .descriptorCount = 1,
        .descriptorType = VK_DESCRIPTOR_TYPE_STORAGE_BUFFER,
        .pBufferInfo = &dbi,
    };
    vkUpdateDescriptorSets(g->dev, 1, &w, 0, NULL);

    VkCommandPoolCreateInfo cpi = {
        .sType = VK_STRUCTURE_TYPE_COMMAND_POOL_CREATE_INFO,
        .queueFamilyIndex = fam,
    };
    CHECK(vkCreateCommandPool(g->dev, &cpi, NULL, &g->pool));
}

// Pre-records a reusable command buffer holding `dispatches` identical dispatches.
static VkCommandBuffer record(struct gpu *g, uint32_t iters, uint32_t groups, uint32_t dispatches) {
    VkCommandBufferAllocateInfo cbai = {
        .sType = VK_STRUCTURE_TYPE_COMMAND_BUFFER_ALLOCATE_INFO,
        .commandPool = g->pool,
        .level = VK_COMMAND_BUFFER_LEVEL_PRIMARY,
        .commandBufferCount = 1,
    };
    VkCommandBuffer cb;
    CHECK(vkAllocateCommandBuffers(g->dev, &cbai, &cb));
    VkCommandBufferBeginInfo bi = {.sType = VK_STRUCTURE_TYPE_COMMAND_BUFFER_BEGIN_INFO};
    CHECK(vkBeginCommandBuffer(cb, &bi));
    vkCmdBindPipeline(cb, VK_PIPELINE_BIND_POINT_COMPUTE, g->pipe);
    vkCmdBindDescriptorSets(cb, VK_PIPELINE_BIND_POINT_COMPUTE, g->layout, 0, 1, &g->set, 0, NULL);
    vkCmdPushConstants(cb, g->layout, VK_SHADER_STAGE_COMPUTE_BIT, 0, 4, &iters);
    for (uint32_t d = 0; d < dispatches; d++) vkCmdDispatch(cb, groups, 1, 1);
    CHECK(vkEndCommandBuffer(cb));
    return cb;
}

// One dispatch of x by y workgroups.
static VkCommandBuffer record_grid(struct gpu *g, uint32_t iters, uint32_t x, uint32_t y) {
    VkCommandBufferAllocateInfo cbai = {
        .sType = VK_STRUCTURE_TYPE_COMMAND_BUFFER_ALLOCATE_INFO,
        .commandPool = g->pool,
        .level = VK_COMMAND_BUFFER_LEVEL_PRIMARY,
        .commandBufferCount = 1,
    };
    VkCommandBuffer cb;
    CHECK(vkAllocateCommandBuffers(g->dev, &cbai, &cb));
    VkCommandBufferBeginInfo bi = {.sType = VK_STRUCTURE_TYPE_COMMAND_BUFFER_BEGIN_INFO};
    CHECK(vkBeginCommandBuffer(cb, &bi));
    vkCmdBindPipeline(cb, VK_PIPELINE_BIND_POINT_COMPUTE, g->pipe);
    vkCmdBindDescriptorSets(cb, VK_PIPELINE_BIND_POINT_COMPUTE, g->layout, 0, 1, &g->set, 0, NULL);
    vkCmdPushConstants(cb, g->layout, VK_SHADER_STAGE_COMPUTE_BIT, 0, 4, &iters);
    vkCmdDispatch(cb, x, y, 1);
    CHECK(vkEndCommandBuffer(cb));
    return cb;
}

static VkFence make_fence(struct gpu *g) {
    VkFenceCreateInfo fci = {.sType = VK_STRUCTURE_TYPE_FENCE_CREATE_INFO};
    VkFence f;
    CHECK(vkCreateFence(g->dev, &fci, NULL, &f));
    return f;
}

static void submit(struct gpu *g, VkCommandBuffer cb, VkFence f) {
    VkSubmitInfo si = {
        .sType = VK_STRUCTURE_TYPE_SUBMIT_INFO,
        .commandBufferCount = 1,
        .pCommandBuffers = &cb,
    };
    CHECK(vkQueueSubmit(g->queue, 1, &si, f));
}

static void report(const char *mode, float *lat, uint32_t n, double period_ms, double elapsed_ms) {
    qsort(lat, n, sizeof(float), cmp_f);
    uint32_t over = 0;
    double sum = 0, missed = 0;
    for (uint32_t i = 0; i < n; i++) {
        sum += lat[i];
        if (period_ms > 0 && lat[i] > period_ms) {
            over++;
            missed += (uint32_t)(lat[i] / period_ms);
        }
    }
    printf("{\"mode\":\"%s\",\"n\":%u,\"elapsed_s\":%.2f,\"mean_ms\":%.3f,\"p50_ms\":%.3f,"
           "\"p90_ms\":%.3f,\"p99_ms\":%.3f,\"max_ms\":%.3f,\"over_period\":%u,"
           "\"missed_periods\":%.0f,\"rate_hz\":%.2f}\n",
           mode, n, elapsed_ms / 1e3, n ? sum / n : 0, pct(lat, n, 0.50), pct(lat, n, 0.90),
           pct(lat, n, 0.99), n ? lat[n - 1] : 0, over, missed, n / (elapsed_ms / 1e3));
}

static void sleep_until(double t_ms) {
    struct timespec ts = {.tv_sec = (time_t)(t_ms / 1e3),
                          .tv_nsec = (long)((t_ms - (double)(time_t)(t_ms / 1e3) * 1e3) * 1e6)};
    clock_nanosleep(CLOCK_MONOTONIC, TIMER_ABSTIME, &ts, NULL);
}

int main(int argc, char **argv) {
    if (argc < 3) {
        fprintf(stderr, "usage: vkprobe probe <hz> | load <iters> <groups> <dispatches> <inflight> <low|medium> [sleep_us]\n"
                        "       vkprobe vsync <iters> <groups> <offset_us> <window_us>\n"
                        "       vkprobe round <iters> <max_groups> [rows] [reps]\n");
        return 2;
    }
    signal(SIGINT, on_sig);
    signal(SIGTERM, on_sig);
    const char *spv = getenv("VKPROBE_SPV") ? getenv("VKPROBE_SPV") : "burn.spv";
    float *lat = malloc(MAX_SAMPLES * sizeof(float));
    uint32_t n = 0;
    struct gpu g;

    if (!strcmp(argv[1], "probe")) {
        double period_ms = 1e3 / atof(argv[2]);
        gpu_init(&g, 1, 0, spv);
        VkCommandBuffer cb = record(&g, 1, 1, 1);
        VkFence f = make_fence(&g);
        double start = now_ms(), next = start;
        while (!g_stop && n < MAX_SAMPLES) {
            double t0 = now_ms();
            submit(&g, cb, f);
            CHECK(vkWaitForFences(g.dev, 1, &f, VK_TRUE, UINT64_MAX));
            double t1 = now_ms();
            CHECK(vkResetFences(g.dev, 1, &f));
            lat[n++] = (float)(t1 - t0);
            // Next vblank-like deadline strictly after completion.
            do next += period_ms; while (next <= t1);
            struct timespec ts = {.tv_sec = (time_t)(next / 1e3),
                                  .tv_nsec = (long)((next - (double)(time_t)(next / 1e3) * 1e3) * 1e6)};
            clock_nanosleep(CLOCK_MONOTONIC, TIMER_ABSTIME, &ts, NULL);
        }
        report("probe", lat, n, period_ms, now_ms() - start);
        return 0;
    }

    if (!strcmp(argv[1], "load") && argc >= 7) {
        uint32_t iters = (uint32_t)strtoul(argv[2], NULL, 10);
        uint32_t groups = (uint32_t)strtoul(argv[3], NULL, 10);
        uint32_t dispatches = (uint32_t)strtoul(argv[4], NULL, 10);
        uint32_t inflight = (uint32_t)strtoul(argv[5], NULL, 10);
        int low = !strcmp(argv[6], "low");
        long sleep_us = argc >= 8 ? atol(argv[7]) : 0;
        if (inflight < 1 || inflight > MAX_INFLIGHT) { fprintf(stderr, "inflight 1..%d\n", MAX_INFLIGHT); return 2; }
        gpu_init(&g, groups, low, spv);
        VkCommandBuffer cb = record(&g, iters, groups, dispatches);
        VkFence fences[MAX_INFLIGHT];
        double t_submit[MAX_INFLIGHT];
        for (uint32_t i = 0; i < inflight; i++) {
            fences[i] = make_fence(&g);
            t_submit[i] = now_ms();
            submit(&g, cb, fences[i]);
        }
        double start = now_ms();
        for (uint32_t slot = 0; !g_stop && n < MAX_SAMPLES; slot = (slot + 1) % inflight) {
            CHECK(vkWaitForFences(g.dev, 1, &fences[slot], VK_TRUE, UINT64_MAX));
            lat[n++] = (float)(now_ms() - t_submit[slot]);
            CHECK(vkResetFences(g.dev, 1, &fences[slot]));
            if (sleep_us > 0) {
                struct timespec ts = {.tv_sec = sleep_us / 1000000, .tv_nsec = (sleep_us % 1000000) * 1000};
                nanosleep(&ts, NULL);
            }
            t_submit[slot] = now_ms();
            submit(&g, cb, fences[slot]);
        }
        vkDeviceWaitIdle(g.dev);
        report(low ? "load-low" : "load-medium", lat, n, 0, now_ms() - start);
        return 0;
    }

    if (!strcmp(argv[1], "round") && argc >= 4) {
        uint32_t iters = (uint32_t)strtoul(argv[2], NULL, 10);
        uint32_t max_groups = (uint32_t)strtoul(argv[3], NULL, 10);
        uint32_t rows = argc >= 5 ? (uint32_t)strtoul(argv[4], NULL, 10) : 1;
        uint32_t reps = argc >= 6 ? (uint32_t)strtoul(argv[5], NULL, 10) : 5;
        gpu_init(&g, max_groups, 0, spv);
        VkFence f = make_fence(&g);
        printf("{\"mode\":\"round\",\"iters\":%u,\"rows\":%u,\"reps\":%u,\"ms\":{", iters, rows, reps);
        for (uint32_t x = 1; x <= max_groups && !g_stop; x++) {
            VkCommandBuffer cb = record_grid(&g, iters, x, rows);
            double best = 0;
            for (uint32_t r = 0; r < reps; r++) {
                double t0 = now_ms();
                submit(&g, cb, f);
                CHECK(vkWaitForFences(g.dev, 1, &f, VK_TRUE, UINT64_MAX));
                double dt = now_ms() - t0;
                CHECK(vkResetFences(g.dev, 1, &f));
                if (r == 0 || dt < best) best = dt;
            }
            vkFreeCommandBuffers(g.dev, g.pool, 1, &cb);
            printf("%s\"%u\":%.3f", x > 1 ? "," : "", x * rows, best);
        }
        printf("}}\n");
        return 0;
    }

    if (!strcmp(argv[1], "vsync") && argc >= 6) {
        uint32_t iters = (uint32_t)strtoul(argv[2], NULL, 10);
        uint32_t groups = (uint32_t)strtoul(argv[3], NULL, 10);
        double offset_ms = atof(argv[4]) / 1e3, window_ms = atof(argv[5]) / 1e3;
        if (wlv_start() != 0) return 1;
        gpu_init(&g, groups, 0, spv);
        VkCommandBuffer cb = record(&g, iters, groups, 1);
        VkFence f = make_fence(&g);
        double start = now_ms(), job_ms = 0, vbl = 0, last, period;
        uint64_t frames0 = wlv_frames();
        while (!g_stop && n < MAX_SAMPLES) {
            // Re-anchor on the newest presentation timestamp, then take the earliest
            // interval that is new and whose window still has room for a job.
            wlv_get(&last, &period);
            double target = fmax(now_ms() - offset_ms - window_ms + job_ms, vbl + period * 0.5);
            vbl = last + ceil((target - last) / period) * period;
            double open_at = vbl + offset_ms, close_at = open_at + window_ms;
            sleep_until(open_at);
            // job_ms is a moving average of job cost: do not start a job that is
            // likely to overrun the window.
            for (double t0 = now_ms(); !g_stop && n < MAX_SAMPLES && t0 + job_ms <= close_at; t0 = now_ms()) {
                submit(&g, cb, f);
                CHECK(vkWaitForFences(g.dev, 1, &f, VK_TRUE, UINT64_MAX));
                CHECK(vkResetFences(g.dev, 1, &f));
                float dt = (float)(now_ms() - t0);
                lat[n++] = dt;
                job_ms = job_ms * 0.8 + dt * 0.2;
            }
        }
        double elapsed = now_ms() - start;
        fprintf(stderr, "vsync: period %.4f ms, own window presented at %.1f fps\n", period,
                (double)(wlv_frames() - frames0) / (elapsed / 1e3));
        report("vsync", lat, n, 0, elapsed);
        return 0;
    }

    fprintf(stderr, "bad arguments\n");
    return 2;
}
