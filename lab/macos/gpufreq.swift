// gpufreq: what the GPU's power controller did, for lab/metal.py clock.
//
// Every interval it prints one JSON line: the share of the time the GPU spent in each of its
// performance states, and the power it drew. The numbers are IOReport's, the source
// `powermetrics --samplers gpu_power` reads, taken without root: the "GPU Stats" group's
// "GPU Performance States" channel (residency per state) and the "Energy Model" group's
// "GPU Energy". The first line is the table of the states' frequencies and voltages from the
// device tree (`voltage-states9` of the `pmgr` node, pairs of Hz and mV), so a state's index can be
// read as a clock.
//
//     {"mhz":[...],"mv":[...]}
//     {"s":0.5,"states":{"OFF":0.98,"P1":0.02,...},"gpu_w":0.03}
//
// IOReport is a private library. Its calls are declared here as other tools use them (macmon,
// socpowerbud); nothing guarantees them across macOS versions, so a missing channel is an error
// and not a zero.
//
// Usage: gpufreq [interval_ms]      default 500; runs until SIGTERM
// Build: swiftc -O -swift-version 5 -o lab/macos/gpufreq lab/macos/gpufreq.swift -lIOReport

import Foundation
import IOKit

typealias IOReportSubscription = OpaquePointer

@_silgen_name("IOReportCopyChannelsInGroup")
func IOReportCopyChannelsInGroup(_ group: CFString?, _ subgroup: CFString?, _ a: UInt64, _ b: UInt64,
                                 _ c: UInt64) -> Unmanaged<CFMutableDictionary>?
@_silgen_name("IOReportMergeChannels")
func IOReportMergeChannels(_ a: CFMutableDictionary, _ b: CFMutableDictionary, _ nothing: CFTypeRef?)
@_silgen_name("IOReportCreateSubscription")
func IOReportCreateSubscription(_ a: UnsafeRawPointer?, _ channels: CFMutableDictionary,
                                _ subscribed: UnsafeMutablePointer<Unmanaged<CFMutableDictionary>?>,
                                _ id: UInt64, _ nothing: CFTypeRef?) -> IOReportSubscription?
@_silgen_name("IOReportCreateSamples")
func IOReportCreateSamples(_ sub: IOReportSubscription, _ channels: CFMutableDictionary,
                           _ nothing: CFTypeRef?) -> Unmanaged<CFDictionary>?
@_silgen_name("IOReportCreateSamplesDelta")
func IOReportCreateSamplesDelta(_ a: CFDictionary, _ b: CFDictionary, _ nothing: CFTypeRef?) -> Unmanaged<CFDictionary>?
@_silgen_name("IOReportChannelGetGroup")
func IOReportChannelGetGroup(_ channel: CFDictionary) -> Unmanaged<CFString>?
@_silgen_name("IOReportChannelGetSubGroup")
func IOReportChannelGetSubGroup(_ channel: CFDictionary) -> Unmanaged<CFString>?
@_silgen_name("IOReportChannelGetChannelName")
func IOReportChannelGetChannelName(_ channel: CFDictionary) -> Unmanaged<CFString>?
@_silgen_name("IOReportChannelGetUnitLabel")
func IOReportChannelGetUnitLabel(_ channel: CFDictionary) -> Unmanaged<CFString>?
@_silgen_name("IOReportStateGetCount")
func IOReportStateGetCount(_ channel: CFDictionary) -> Int32
@_silgen_name("IOReportStateGetNameForIndex")
func IOReportStateGetNameForIndex(_ channel: CFDictionary, _ index: Int32) -> Unmanaged<CFString>?
@_silgen_name("IOReportStateGetResidency")
func IOReportStateGetResidency(_ channel: CFDictionary, _ index: Int32) -> Int64
@_silgen_name("IOReportSimpleGetIntegerValue")
func IOReportSimpleGetIntegerValue(_ channel: CFDictionary, _ index: Int32) -> Int64

func die(_ message: String) -> Never {
    fputs("gpufreq: \(message)\n", stderr)
    exit(1)
}

func text(_ s: Unmanaged<CFString>?) -> String {
    s.map { $0.takeUnretainedValue() as String } ?? ""
}

/// The GPU's operating points from the device tree: (MHz, mV) per state, lowest first.
func operatingPoints() -> ([Double], [Int]) {
    var iterator: io_iterator_t = 0
    guard IOServiceGetMatchingServices(kIOMainPortDefault, IOServiceMatching("AppleARMIODevice"), &iterator) == KERN_SUCCESS
    else { return ([], []) }
    defer { IOObjectRelease(iterator) }
    while case let entry = IOIteratorNext(iterator), entry != 0 {
        defer { IOObjectRelease(entry) }
        var name = [CChar](repeating: 0, count: 128)
        IORegistryEntryGetName(entry, &name)
        guard String(cString: name) == "pmgr",
              let data = IORegistryEntryCreateCFProperty(entry, "voltage-states9" as CFString, kCFAllocatorDefault, 0)?
                  .takeRetainedValue() as? Data
        else { continue }
        let words = data.withUnsafeBytes { Array($0.bindMemory(to: UInt32.self)) }
        var mhz: [Double] = [], mv: [Int] = []
        for i in stride(from: 0, to: words.count - 1, by: 2) where words[i] != 0 {
            mhz.append(Double(words[i]) / 1e6)
            mv.append(Int(words[i + 1]))
        }
        return (mhz, mv)
    }
    return ([], [])
}

func joules(_ value: Int64, _ unit: String) -> Double {
    switch unit.trimmingCharacters(in: .whitespaces) {
    case "mJ": return Double(value) / 1e3
    case "uJ": return Double(value) / 1e6
    case "nJ": return Double(value) / 1e9
    default: die("energy unit \(unit)")
    }
}

setvbuf(stdout, nil, _IOLBF, 0)
let interval = (CommandLine.arguments.count > 1 ? Double(CommandLine.arguments[1]) ?? 500 : 500) / 1e3

guard let states = IOReportCopyChannelsInGroup("GPU Stats" as CFString, "GPU Performance States" as CFString, 0, 0, 0)?
    .takeRetainedValue(),
    let energy = IOReportCopyChannelsInGroup("Energy Model" as CFString, nil, 0, 0, 0)?.takeRetainedValue()
else { die("IOReport has no GPU Stats or Energy Model group") }
IOReportMergeChannels(states, energy, nil)
var subscribed: Unmanaged<CFMutableDictionary>?
guard let sub = IOReportCreateSubscription(nil, states, &subscribed, 0, nil), let channels = subscribed?.takeRetainedValue()
else { die("IOReportCreateSubscription failed") }

let (mhz, mv) = operatingPoints()
print("{\"mhz\":[\(mhz.map { String(format: "%.1f", $0) }.joined(separator: ","))],"
    + "\"mv\":[\(mv.map(String.init).joined(separator: ","))]}")

func sample() -> (CFDictionary, UInt64) {
    guard let s = IOReportCreateSamples(sub, channels, nil)?.takeRetainedValue() else { die("IOReportCreateSamples failed") }
    return (s, clock_gettime_nsec_np(CLOCK_UPTIME_RAW))
}

var (previous, t0) = sample()
while true {
    Thread.sleep(forTimeInterval: interval)
    let (current, t1) = sample()
    guard let delta = IOReportCreateSamplesDelta(previous, current, nil)?.takeRetainedValue() as? [String: Any],
          let list = delta["IOReportChannels"] as? [CFDictionary]
    else { die("IOReportCreateSamplesDelta failed") }
    let seconds = Double(t1 - t0) / 1e9
    var residency: [(String, Int64)] = []
    var gpu: Double?
    for channel in list {
        let group = text(IOReportChannelGetGroup(channel)), name = text(IOReportChannelGetChannelName(channel))
        if group == "GPU Stats", name == "GPUPH" {
            for i in 0..<IOReportStateGetCount(channel) {
                residency.append((text(IOReportStateGetNameForIndex(channel, i)), IOReportStateGetResidency(channel, i)))
            }
        } else if group == "Energy Model", name == "GPU Energy" {
            gpu = joules(IOReportSimpleGetIntegerValue(channel, 0), text(IOReportChannelGetUnitLabel(channel)))
        }
    }
    let total = residency.reduce(0) { $0 + $1.1 }
    guard total > 0, let gpuJ = gpu else { die("no GPUPH residency or GPU Energy in the sample") }
    let shares = residency.map { "\"\($0.0)\":\(String(format: "%.4f", Double($0.1) / Double(total)))" }
    print("{\"s\":\(String(format: "%.3f", seconds)),\"states\":{\(shares.joined(separator: ","))},"
        + "\"gpu_w\":\(String(format: "%.3f", gpuJ / seconds))}")
    (previous, t0) = (current, t1)
}
