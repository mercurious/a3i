// frames: the macOS counterpart of es2gears_wayland for lab/parity.py.
//
// A 300x300 floating window redraws its Metal layer on every display-link tick at 120 Hz, with a
// clear colour that changes every frame so the window server has to composite each one, and counts
// the frames the window server actually presented (presentedTime > 0; dropped drawables are not
// counted). Every 5 s it prints
//
//     N frames in S seconds = F FPS max_gap_ms G thermal T
//
// G is the largest gap between consecutive presented frames (the previous window's last frame
// carried over; with no frame at all, the time since the last one), T is
// ProcessInfo.thermalState (0 nominal ... 3 critical). The prefix matches run.Gears' regex.
//
// Usage: frames            runs until SIGTERM
// Build: swiftc -O -swift-version 5 -parse-as-library -o lab/macos/frames lab/macos/frames.swift

import AppKit
import Metal
import QuartzCore

/// Presented times, appended from Metal's presented handlers and taken by the report timer.
final class Presented {
    private let lock = NSLock()
    private var times: [CFTimeInterval] = []

    func add(_ t: CFTimeInterval) {
        lock.lock()
        times.append(t)
        lock.unlock()
    }

    func take() -> [CFTimeInterval] {
        lock.lock()
        let out = times
        times = []
        lock.unlock()
        return out
    }
}

final class FrameView: NSView {
    private let metal = CAMetalLayer()
    private let queue: MTLCommandQueue
    private let presented: Presented
    private var tick = 0
    private var link: CADisplayLink?

    init(frame: NSRect, device: MTLDevice, presented: Presented) {
        guard let queue = device.makeCommandQueue() else {
            fputs("frames: no Metal command queue\n", stderr)
            exit(1)
        }
        self.queue = queue
        self.presented = presented
        super.init(frame: frame)
        metal.device = device
        metal.pixelFormat = .bgra8Unorm
        metal.contentsScale = 2
        metal.drawableSize = CGSize(width: 600, height: 600)
        layer = metal  // before wantsLayer: a layer-hosting view
        wantsLayer = true
    }

    required init?(coder: NSCoder) {
        fatalError("init(coder:) is not used")
    }

    override func viewDidMoveToWindow() {
        super.viewDidMoveToWindow()
        guard window != nil, link == nil else { return }
        let l = displayLink(target: self, selector: #selector(step(_:)))
        // Without it ProMotion may run the window below 120 Hz.
        l.preferredFrameRateRange = CAFrameRateRange(minimum: 120, maximum: 120, preferred: 120)
        l.add(to: .main, forMode: .common)
        link = l
    }

    @objc func step(_ link: CADisplayLink) {
        guard let drawable = metal.nextDrawable(), let cmd = queue.makeCommandBuffer() else { return }
        tick += 1
        let p = Double(tick % 120) / 120
        let pass = MTLRenderPassDescriptor()
        pass.colorAttachments[0].texture = drawable.texture
        pass.colorAttachments[0].loadAction = .clear
        pass.colorAttachments[0].storeAction = .store
        pass.colorAttachments[0].clearColor = MTLClearColor(red: p, green: 1 - p, blue: 0.5, alpha: 1)
        cmd.makeRenderCommandEncoder(descriptor: pass)?.endEncoding()
        let presented = self.presented
        drawable.addPresentedHandler { d in
            if d.presentedTime > 0 {
                presented.add(d.presentedTime)
            }
        }
        cmd.present(drawable)
        cmd.commit()
    }
}

@main
enum Frames {
    static var keep: [AnyObject] = []

    static func main() {
        setvbuf(stdout, nil, _IOLBF, 0)
        let app = NSApplication.shared
        app.setActivationPolicy(.regular)
        // No App Nap while it measures.
        let activity = ProcessInfo.processInfo.beginActivity(
            options: [.userInitiated, .latencyCritical], reason: "a3i frames")
        guard let device = MTLCreateSystemDefaultDevice() else {
            fputs("frames: no Metal device\n", stderr)
            exit(1)
        }
        let presented = Presented()
        let rect = NSRect(x: 40, y: 40, width: 300, height: 300)
        let window = NSWindow(contentRect: rect, styleMask: [.titled], backing: .buffered, defer: false)
        window.title = "a3i frames"
        window.level = .floating  // above Chrome, as es2gears was on KWin
        window.contentView = FrameView(frame: rect, device: device, presented: presented)
        window.makeKeyAndOrderFront(nil)
        app.activate(ignoringOtherApps: true)

        var last = CACurrentMediaTime()
        var lastPresented: CFTimeInterval?
        let timer = Timer(timeInterval: 5.0, repeats: true) { _ in
            let now = CACurrentMediaTime()
            let times = presented.take().sorted()
            var gap = 0.0
            var prev = lastPresented
            for t in times {
                if let p = prev {
                    gap = max(gap, t - p)
                }
                prev = t
            }
            if times.isEmpty, let p = lastPresented {
                gap = now - p
            }
            lastPresented = prev
            let secs = now - last
            last = now
            print(String(format: "%ld frames in %.3f seconds = %.3f FPS max_gap_ms %.1f thermal %ld",
                         times.count, secs, Double(times.count) / secs, gap * 1e3,
                         ProcessInfo.processInfo.thermalState.rawValue))
        }
        RunLoop.main.add(timer, forMode: .common)
        keep = [activity as AnyObject, window, timer]
        app.run()
    }
}
