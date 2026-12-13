// burn: the Metal twin of lab/burn.comp and `vkprobe load`, for lab/metal.py clock.
//
// The same calibrated busy-work as the Vulkan probe: 64 threads a group, each running
//
//     x = fract(x * 1.61803398875 + 0.5) + float(k & 1)
//
// `iters` times on one float of a shared buffer. Jobs run one at a time: a command buffer with one
// dispatch of `groups` groups is committed and waited for, then the next. With `sleep_us` the
// GPU idles that long after each job, as in `vkprobe load ... sleep_us`. `groups` 0 commits a
// command buffer with nothing in it: the cost of a submission alone.
//
// After `seconds` it prints one JSON line with vkprobe's keys: per job, the wall time from commit
// to completion (mean_ms, p50_ms, p90_ms, p99_ms, max_ms) and the rate. Metal also reports what
// vkprobe cannot see: gpu_p50_ms is the time the GPU spent on the job (gpuEndTime - gpuStartTime)
// and encode_p50_ms the time to build the command buffer, which is not part of the wall time.
//
// The shader is compiled with Metal's defaults (fast math on); burn.comp carries no `precise`.
//
// Usage: burn <iters> <groups> <seconds> [sleep_us]
// Build: swiftc -O -swift-version 5 -o lab/macos/burn lab/macos/burn.swift

import Foundation
import Metal

let source = """
#include <metal_stdlib>
using namespace metal;

kernel void burn(device float *data [[buffer(0)]], constant uint &iters [[buffer(1)]],
                 uint3 gid [[thread_position_in_grid]]) {
    uint i = gid.x;
    float x = data[i];
    for (uint k = 0u; k < iters; k++) {
        x = fract(x * 1.61803398875f + 0.5f) + float(k & 1u);
    }
    data[i] = x;
}
"""
let threads = 64  // local_size_x of burn.comp

func die(_ message: String) -> Never {
    fputs("burn: \(message)\n", stderr)
    exit(1)
}

func nowMs() -> Double {
    Double(clock_gettime_nsec_np(CLOCK_UPTIME_RAW)) / 1e6
}

func pct(_ sorted: [Double], _ p: Double) -> Double {
    sorted.isEmpty ? 0 : sorted[Int(p * Double(sorted.count - 1) + 0.5)]
}

let args = CommandLine.arguments
guard args.count >= 4, var iters = UInt32(args[1]), let groups = Int(args[2]), let seconds = Double(args[3]) else {
    die("usage: burn <iters> <groups> <seconds> [sleep_us]")
}
let sleepUs = args.count > 4 ? Int(args[4]) ?? 0 : 0

guard let device = MTLCreateSystemDefaultDevice(), let queue = device.makeCommandQueue() else { die("no Metal device") }
let pipeline: MTLComputePipelineState
do {
    let library = try device.makeLibrary(source: source, options: nil)
    pipeline = try device.makeComputePipelineState(function: library.makeFunction(name: "burn")!)
} catch {
    die("\(error)")
}
let count = max(groups, 1) * threads
guard let data = device.makeBuffer(length: count * MemoryLayout<Float>.stride, options: .storageModeShared) else {
    die("no buffer")
}
let floats = data.contents().bindMemory(to: Float.self, capacity: count)
for i in 0..<count {
    floats[i] = Float(i % 97) / 97
}

var stop = false
signal(SIGINT, SIG_IGN)
signal(SIGTERM, SIG_IGN)
let sources = [SIGINT, SIGTERM].map { sig -> DispatchSourceSignal in
    let s = DispatchSource.makeSignalSource(signal: sig, queue: .global())
    s.setEventHandler { stop = true }
    s.resume()
    return s
}

var wall: [Double] = [], gpu: [Double] = [], encode: [Double] = []
let start = nowMs()
while !stop, nowMs() - start < seconds * 1e3 {
    let t0 = nowMs()
    guard let cmd = queue.makeCommandBuffer() else { die("no command buffer") }
    if groups > 0 {
        guard let enc = cmd.makeComputeCommandEncoder() else { die("no encoder") }
        enc.setComputePipelineState(pipeline)
        enc.setBuffer(data, offset: 0, index: 0)
        enc.setBytes(&iters, length: MemoryLayout<UInt32>.size, index: 1)
        enc.dispatchThreadgroups(MTLSize(width: groups, height: 1, depth: 1),
                                 threadsPerThreadgroup: MTLSize(width: threads, height: 1, depth: 1))
        enc.endEncoding()
    }
    let t1 = nowMs()
    cmd.commit()
    cmd.waitUntilCompleted()
    let t2 = nowMs()
    if cmd.status != .completed {
        die("command buffer failed: \(String(describing: cmd.error))")
    }
    encode.append(t1 - t0)
    wall.append(t2 - t1)
    gpu.append((cmd.gpuEndTime - cmd.gpuStartTime) * 1e3)
    if sleepUs > 0 {
        var ts = timespec(tv_sec: sleepUs / 1_000_000, tv_nsec: (sleepUs % 1_000_000) * 1000)
        nanosleep(&ts, nil)
    }
}
let elapsed = nowMs() - start
_ = sources
let n = wall.count
let mean = n > 0 ? wall.reduce(0, +) / Double(n) : 0
wall.sort()
gpu.sort()
encode.sort()
print(String(format: "{\"mode\":\"burn\",\"iters\":%u,\"groups\":%d,\"sleep_us\":%d,\"n\":%d,\"elapsed_s\":%.2f,"
        + "\"mean_ms\":%.3f,\"p50_ms\":%.3f,\"p90_ms\":%.3f,\"p99_ms\":%.3f,\"max_ms\":%.3f,\"rate_hz\":%.2f,"
        + "\"gpu_p50_ms\":%.3f,\"gpu_p99_ms\":%.3f,\"encode_p50_ms\":%.3f}",
    iters, groups, sleepUs, n, elapsed / 1e3, mean, pct(wall, 0.50), pct(wall, 0.90), pct(wall, 0.99),
    wall.last ?? 0, Double(n) / (elapsed / 1e3), pct(gpu, 0.50), pct(gpu, 0.99), pct(encode, 0.50)))
