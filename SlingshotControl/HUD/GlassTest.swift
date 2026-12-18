import AppKit
import SwiftUI

/// A scripted pull for checks without hands: sweep across the arc, aim at
/// the target item, click open, turn over its windows, back to the middle,
/// release (8 s a cycle). Drives the real NodeLogic through an ArcHUD.
@MainActor
final class HUDScript {
    static let period = 8.0
    let hud: ArcHUD
    let target: Int
    var releaseAt: Double?          // lift the fingers here instead (render scenes)
    var reach = 0.13                // pull length while aiming (render: the rubber band)
    private var lastT = 0.0

    init(hud: ArcHUD, target: Int) {
        self.hud = hud
        self.target = target
    }

    /// Lab-like items: 8 desktops, 0-4 windows (desktop 4 has 3), numbers only.
    static let labWindows = [0, 2, 1, 3, 0, 4, 1, 2]
    static func labItems() -> [HUDItem] {
        labWindows.enumerated().map { k, n in
            HUDItem(kind: .desktop(k + 1), icon: nil, windowIcons: Array(repeating: nil, count: n))
        }
    }

    /// Hand launch angle and pull length at script time t; nil = no touch.
    func hand(_ t: Double) -> (a: Double, r: Double)? {
        if let r = releaseAt, t >= r { return nil }
        let goal = hud.logic.angles[target]
        func mix(_ a: Double, _ b: Double, _ u: Double) -> Double {
            let e = max(0, min(1, u))
            return a + (b - a) * e * e * (3 - 2 * e)
        }
        switch t {
        case ..<0.15: return nil
        case ..<0.5: return (175, mix(0, 0.13, (t - 0.15) / 0.35))
        case ..<2.6: return (mix(175, 5, (t - 0.5) / 2.1), 0.13)
        case ..<3.3: return (mix(5, goal, (t - 2.6) / 0.7), mix(0.13, reach, (t - 2.6) / 0.7))
        case ..<3.5: return (goal, reach)
        case ..<5.5: return (goal + 38 * sin(2 * .pi * (t - 3.5) / 2.0), reach)
        case ..<6.0: return (goal, mix(reach, 0.02, (t - 5.5) / 0.5))
        case ..<6.2: return (goal, 0.02)
        default: return nil
        }
    }

    /// Feed script time t (a new cycle when t goes back) at clock `now`.
    func feed(_ t: Double, now: Double) {
        if t < lastT { lastT = 0 }
        if lastT < 3.4 && t >= 3.4 { hud.press() }   // the click
        lastT = t
        let pad = hud.p.padAspect
        let c = hand(t).map { h -> Point in
            let a = h.a * .pi / 180
            return Point(x: 0.5 - h.r * cos(a), y: 0.5 - h.r * sin(a) * pad)
        }
        hud.update(c, now: now)
    }

    /// Run from 0 to t in 8 ms frames (virtual clock = script time).
    func run(to t: Double, from start: Double = 0) {
        var s = start
        while s <= t + 1e-9 {
            feed(s, now: s)
            s += 0.008
        }
    }
}

/// `--glass-test [S]`: the v3.1 HUD (ArcHUDView, clear glass) live over the
/// screen, driven by HUDScript; prints frame timing and CPU at the end.
///   --glass-real    this Mac's spaces and windows (icons) instead of 8 desktops
///   --glass-hold T  freeze at script time T (2.0 aimed, 4.6 windows open)
///   --glass-plain   flat fills instead of glass (cost baseline)
///   --glass-fps N   draw N times a second (input stays 120 Hz)
@MainActor
enum GlassTest {
    struct Unavailable: Error, CustomStringConvertible {
        var description: String { "Liquid Glass needs macOS 26" }
    }

    private static var keep: [AnyObject] = []
    private static var timer: Timer?

    static func run(seconds: Double) throws {
        guard #available(macOS 26, *) else { throw Unavailable() }
        let p = try Params.bundled()
        let args = CommandLine.arguments
        func arg(_ name: String) -> String? {
            guard let k = args.firstIndex(of: name), k + 1 < args.count else { return nil }
            return args[k + 1]
        }
        guard let screen = NSScreen.underPointer else { return }
        var items = HUDScript.labItems()
        var target = 3
        if args.contains("--glass-real") {
            let m = SpaceModel.read()
            items = HUDItem.from(m, icons: IconCache())
            let counts = items.map(\.windowCount)
            target = counts.indices.max { counts[$0] < counts[$1] } ?? 0
            print(m.describe())
        }
        let hud = ArcHUD(p, items: items)
        hud.logic.focusByWindows = true  // as the app
        let script = HUDScript(hud: hud, target: target)
        let plain = args.contains("--glass-plain")
        let hold = arg("--glass-hold").flatMap(Double.init)
        let every = (arg("--glass-fps").flatMap(Int.init)).map { max(1, 120 / max(1, $0)) } ?? 1
        var ticks = 0

        let size = screen.frame.size
        let box = ArcGeometry.box(p, screen: size)
        let g = ArcGeometry(p, screen: size, origin: box.origin)
        let panel = OverlayPanel(screen: screen) { EmptyView() }
        panel.cover(screen, box: box)          // the HUD's box only
        let view = ArcHUDView(frame: NSRect(origin: .zero, size: box.size), flat: plain)
        panel.contentView = view
        panel.orderFrontRegardless()
        keep = [panel, hud, script, view]

        if let hold { script.run(to: hold) }
        let t0 = now()
        var last = t0, vt = hold ?? 0
        var intervals: [Double] = []
        let timer = Timer(timeInterval: 0.008, repeats: true) { _ in
            MainActor.assumeIsolated {
                let t = now()
                intervals.append(t - last)
                last = t
                let elapsed = t - t0
                if elapsed > seconds {
                    report(intervals, elapsed, plain ? "flat fill" : "clear glass")
                }
                if let hold {
                    vt += 0.008
                    script.feed(hold, now: vt)
                    view.render(hud.frame(vt, g))
                } else {
                    script.feed(elapsed.truncatingRemainder(dividingBy: HUDScript.period), now: elapsed)
                    ticks += 1
                    if ticks % every == 0 {  // --glass-fps 60: draw every other tick
                        view.isHidden = !hud.visible(elapsed)
                        view.render(hud.frame(elapsed, g))
                    }
                }
            }
        }
        RunLoop.main.add(timer, forMode: .common)
        self.timer = timer
    }

    private static func report(_ intervals: [Double], _ elapsed: Double, _ kind: String) {
        timer?.invalidate()
        let iv = intervals.dropFirst(10).sorted()
        func q(_ f: Double) -> Double {
            iv.isEmpty ? 0 : iv[min(iv.count - 1, Int(Double(iv.count) * f))] * 1000
        }
        var ru = rusage()
        getrusage(RUSAGE_SELF, &ru)
        let cpu = Double(ru.ru_utime.tv_sec + ru.ru_stime.tv_sec)
            + Double(ru.ru_utime.tv_usec + ru.ru_stime.tv_usec) / 1e6
        print(String(format: "glass test %.1f s (%@): timer interval ms median %.2f · p95 %.2f · "
                     + "p99 %.2f · max %.2f (8.00 asked) · app CPU %.0f%% of one core",
                     elapsed, kind, q(0.5), q(0.95), q(0.99), iv.last.map { $0 * 1000 } ?? 0,
                     cpu / elapsed * 100))
        exit(0)
    }
}

/// `--render-hud DIR`: the v3.1 HUD at scripted moments, rendered offscreen
/// as PNGs (flat fills: glass is composited on screen only) over a stand-in
/// desktop - to compare with the Lab's stills (07_video/motion/stills).
@MainActor
enum ArcRender {
    static func run(dir: String) throws {
        let p = try Params.bundled()
        let icons = IconCache()
        let lab = HUDScript.labItems()
        func app(_ name: String) -> HUDItem {
            HUDItem(kind: .app, icon: icons.icon(app: "/System/Applications/\(name).app"),
                    windowIcons: [], name: name)
        }
        func split(_ l: String, _ r: String) -> HUDItem {  // split view: both icons
            let path = { (n: String) in n == "Safari" ? "/Applications/Safari.app" : "/System/Applications/\(n).app" }
            let pair = icons.icon(app: path(l)).flatMap { a in icons.icon(app: path(r)).flatMap { IconCache.pair(a, $0) } }
            return HUDItem(kind: .app, icon: pair, windowIcons: [], name: "\(l) | \(r)")
        }
        let finder = icons.icon(app: "/System/Library/CoreServices/Finder.app")
        let mac: [HUDItem] = [
            app("Notes"), app("Calendar"),
            HUDItem(kind: .desktop(1), icon: nil,
                    windowIcons: [finder, finder, icons.icon(app: "/System/Applications/TextEdit.app")],
                    windowNames: ["Finder", "Finder", "TextEdit"]),
            app("Music"), HUDItem(kind: .desktop(2), icon: nil, windowIcons: []), split("Maps", "Safari"),
        ]
        var crowded = mac  // desktop 1 with 9 windows: 6 slices + "+3"
        crowded[2] = HUDItem(kind: .desktop(1), icon: nil,
                             windowIcons: Array(repeating: finder, count: 9))
        // the rubber band (OpenStyle.band): stretched, and given way
        let bandScenes: [(String, Double, Double)] = [("16_band_stretch", 0.125, 3.38),
                                                      ("17_band_open", 0.17, 3.60)]
        // (name, items, target, script time, release at, current)
        let scenes: [(String, [HUDItem], Int, Double, Double?, Int?)] = [
            ("01_dead_zone", lab, 3, 0.40, nil, 0),
            ("02_sweep", lab, 3, 1.50, nil, 0),
            ("03_aim_desktop4", lab, 3, 3.38, nil, 0),
            ("04_opening", lab, 3, 3.45, nil, 0),
            ("05_open_window", lab, 3, 4.00, nil, 0),
            ("06_open_window_end", lab, 3, 4.60, nil, 0),
            ("07_back_middle", lab, 3, 5.95, nil, 0),
            ("08_release_ball", lab, 3, 4.70, 4.60, 0),
            ("09_release_ring", lab, 3, 4.85, 4.60, 0),
            ("10_cancel", lab, 3, 6.30, nil, 0),
            ("11_mac_aim", mac, 2, 3.38, nil, 4),
            ("12_mac_open", mac, 2, 4.40, nil, 4),
            ("13_mac_sweep", mac, 2, 1.20, nil, 4),
            ("14_overflow_aim", crowded, 2, 3.38, nil, 4),
            ("15_overflow_open", crowded, 2, 4.40, nil, 4),
        ]
        let size = CGSize(width: 1440, height: 900)
        let box = ArcGeometry.box(p, screen: size)
        let g = ArcGeometry(p, screen: size, origin: box.origin)
        for (name, items, target, t, release, cur) in scenes {
            let hud = ArcHUD(p, items: items)
            hud.logic.focusByWindows = true  // as the app
            hud.current = cur
            let script = HUDScript(hud: hud, target: target)
            script.releaseAt = release
            script.run(to: t)
            let root = Backdrop(frame: NSRect(origin: .zero, size: box.size))
            let view = ArcHUDView(frame: root.bounds, flat: true)
            root.addSubview(view)
            let win = NSWindow(contentRect: root.frame, styleMask: [.borderless],
                               backing: .buffered, defer: false)
            win.contentView = root
            view.render(hud.frame(t, g))
            root.layoutSubtreeIfNeeded()
            root.display()
            guard let rep = root.bitmapImageRepForCachingDisplay(in: root.bounds) else { continue }
            root.cacheDisplay(in: root.bounds, to: rep)
            let url = URL(fileURLWithPath: dir).appendingPathComponent("\(name).png")
            try rep.representation(using: .png, properties: [:])?.write(to: url)
        }
        for (name, reach, t) in bandScenes {
            let hud = ArcHUD(p, items: lab)
            hud.logic.focusByWindows = true  // as the app
            hud.current = 0
            hud.logic.setOpening(OpenStyle.band.logicMode, openPull: OpenStyle.bandOpen)
            hud.band = (OpenStyle.bandStart, OpenStyle.bandOpen, OpenStyle.bandGive)
            let script = HUDScript(hud: hud, target: 3)
            script.reach = reach
            script.run(to: t)
            let root = Backdrop(frame: NSRect(origin: .zero, size: box.size))
            let view = ArcHUDView(frame: root.bounds, flat: true)
            root.addSubview(view)
            let win = NSWindow(contentRect: root.frame, styleMask: [.borderless],
                               backing: .buffered, defer: false)
            win.contentView = root
            view.render(hud.frame(t, g))
            root.display()
            guard let rep = root.bitmapImageRepForCachingDisplay(in: root.bounds) else { continue }
            root.cacheDisplay(in: root.bounds, to: rep)
            try rep.representation(using: .png, properties: [:])?
                .write(to: URL(fileURLWithPath: dir).appendingPathComponent("\(name).png"))
        }
        // space previews (F10): stand-in pictures, faint and full
        func fake(_ n: Int) -> CGImage? {
            let w = 480, h = 300
            guard let ctx = CGContext(data: nil, width: w, height: h, bitsPerComponent: 8,
                                      bytesPerRow: 0, space: CGColorSpaceCreateDeviceRGB(),
                                      bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue)
            else { return nil }
            let hue = Double(n) / 8
            ctx.setFillColor(NSColor(hue: hue, saturation: 0.45, brightness: 0.75, alpha: 1).cgColor)
            ctx.fill(CGRect(x: 0, y: 0, width: w, height: h))
            ctx.setFillColor(NSColor(white: 0.97, alpha: 1).cgColor)
            ctx.fill(CGRect(x: 40, y: 40, width: 260, height: 180))
            ctx.fill(CGRect(x: 320, y: 90, width: 130, height: 160))
            return ctx.makeImage()
        }
        let previewScenes: [(String, Double)] = [("18_preview_faint", 0.075), ("19_preview_full", 0.15)]
        for (name, reach) in previewScenes {
            var items = lab
            for k in items.indices { items[k].preview = fake(k) }
            let hud = ArcHUD(p, items: items)
            hud.logic.focusByWindows = true  // as the app
            hud.current = 0
            let script = HUDScript(hud: hud, target: 3)
            script.reach = reach
            script.run(to: 3.38)
            let root = Backdrop(frame: NSRect(origin: .zero, size: box.size))
            let view = ArcHUDView(frame: root.bounds, flat: true)
            root.addSubview(view)
            let win = NSWindow(contentRect: root.frame, styleMask: [.borderless],
                               backing: .buffered, defer: false)
            win.contentView = root
            view.render(hud.frame(3.38, g))
            root.display()
            guard let rep = root.bitmapImageRepForCachingDisplay(in: root.bounds) else { continue }
            root.cacheDisplay(in: root.bounds, to: rep)
            try rep.representation(using: .png, properties: [:])?
                .write(to: URL(fileURLWithPath: dir).appendingPathComponent("\(name).png"))
        }
        // the overview (2026-12-09): a click in the centre, then aiming on
        let overviewScenes: [(String, Double)] = [("20_overview", 0.40), ("21_overview_aim", 3.38)]
        for (name, t) in overviewScenes {
            let hud = ArcHUD(p, items: lab)
            hud.logic.focusByWindows = true  // as the app
            hud.current = 0
            let script = HUDScript(hud: hud, target: 3)
            script.run(to: 0.30)
            hud.showOverview(true, now: 0.30)
            script.run(to: t, from: 0.308)  // go on (from 0 would lift the fingers)
            let root = Backdrop(frame: NSRect(origin: .zero, size: box.size))
            let view = ArcHUDView(frame: root.bounds, flat: true)
            root.addSubview(view)
            let win = NSWindow(contentRect: root.frame, styleMask: [.borderless],
                               backing: .buffered, defer: false)
            win.contentView = root
            view.render(hud.frame(t, g))
            root.display()
            guard let rep = root.bitmapImageRepForCachingDisplay(in: root.bounds) else { continue }
            root.cacheDisplay(in: root.bounds, to: rep)
            try rep.representation(using: .png, properties: [:])?
                .write(to: URL(fileURLWithPath: dir).appendingPathComponent("\(name).png"))
        }
        print("wrote \(scenes.count + bandScenes.count + previewScenes.count + overviewScenes.count) frames to \(dir)")
    }
}

/// A stand-in desktop behind offscreen renders: a soft gradient and two
/// coloured "windows", so translucent bands show what is behind them.
final class Backdrop: NSView {
    override var isFlipped: Bool { true }
    override func draw(_ dirtyRect: NSRect) {
        let grad = NSGradient(colors: [NSColor(srgbRed: 0.33, green: 0.42, blue: 0.55, alpha: 1),
                                       NSColor(srgbRed: 0.55, green: 0.47, blue: 0.40, alpha: 1)])
        grad?.draw(in: bounds, angle: -60)
        NSColor(srgbRed: 0.93, green: 0.93, blue: 0.95, alpha: 1).setFill()
        NSBezierPath(roundedRect: NSRect(x: bounds.width * 0.08, y: bounds.height * 0.10,
                                         width: bounds.width * 0.38, height: bounds.height * 0.42),
                     xRadius: 12, yRadius: 12).fill()
        NSColor(srgbRed: 0.16, green: 0.17, blue: 0.20, alpha: 1).setFill()
        NSBezierPath(roundedRect: NSRect(x: bounds.width * 0.55, y: bounds.height * 0.22,
                                         width: bounds.width * 0.36, height: bounds.height * 0.46),
                     xRadius: 12, yRadius: 12).fill()
    }
}
