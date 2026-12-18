import AppKit
@preconcurrency import ScreenCaptureKit

/// Previews of the spaces (R2's F10, 2026-12-03): a small picture of each
/// desktop and full-screen app, shown outside the arc while it is aimed.
///
/// Mission Control's own thumbnails belong to the Dock and cannot be read,
/// and capturing every space at each pull would be slow. So the space on
/// screen is captured now and then, small (`width` px), without our own
/// windows (the HUD): once it has stayed `settle` s (after an arrival, and
/// every `period` s while it stays). A space's preview is how it looked when
/// it was last on screen.
///
/// Hand test (12/3): fine and smooth, but a space had to be visited first,
/// and switching fast caught pictures mid-slide. Now:
/// - no capture while a switch may be under way: the space must have stayed
///   `settle` s, none after our own switch (`hold`), none while 3+ fingers
///   are down; a picture taken across a space change is dropped
/// - a space never captured gets a sketch: the wallpaper with its windows
///   where they are, as rounded boxes with their app icons (from the window
///   list, no capture); a full-screen app's is its icon on dark
/// Needs Screen Recording for the pictures; the sketches need nothing.
@MainActor
final class PreviewStore {
    /// Off since 2026-12-06 (user: capturing is not stable enough yet): no
    /// capture, no previews in the HUD, no menu item, no Screen Recording row.
    /// The code stays; set true to bring it back.
    nonisolated static let featureOn = false
    static let width = 480          // px of a stored picture
    static let settle = 1.0         // s a space stays before it is captured
    static let period = 10.0        // s between captures while a space stays

    private(set) var images: [UInt64: CGImage] = [:]
    var enabled = true {
        didSet { if enabled { capture() } }
    }
    private var busy = false
    private var timer: Timer?
    private var observer: NSObjectProtocol?
    private var lastError = ""
    private var changes = 0                 // space changes seen
    private var changedAt = -1e9            // when the last one came
    private var heldUntil = -1e9            // our own switch: no capture till then
    private var sketches: [String: CGImage] = [:]
    private var wallpaper: (URL, CGImage)?
    /// pulls in progress: no capture meanwhile (the HUD is up)
    var paused: () -> Bool = { false }

    static var allowed: Bool { CGPreflightScreenCaptureAccess() }

    /// Ask macOS for Screen Recording (a system prompt the first time; after
    /// granting, macOS asks to reopen the app).
    static func requestAccess() { _ = CGRequestScreenCaptureAccess() }

    func start() {
        observer = NSWorkspace.shared.notificationCenter.addObserver(
            forName: NSWorkspace.activeSpaceDidChangeNotification, object: nil,
            queue: .main) { [weak self] _ in
            MainActor.assumeIsolated {
                guard let self else { return }
                self.changes += 1
                self.changedAt = now()
                Task { @MainActor [weak self] in
                    try? await Task.sleep(for: .seconds(Self.settle + 0.05))
                    self?.capture()
                }
            }
        }
        let timer = Timer(timeInterval: Self.period, repeats: true) { [weak self] _ in
            MainActor.assumeIsolated { self?.capture() }
        }
        RunLoop.main.add(timer, forMode: .common)
        self.timer = timer
        capture()
    }

    /// We are about to switch: no capture for a while (the slide).
    func hold(_ seconds: Double = 1.2) {
        heldUntil = max(heldUntil, now() + seconds)
    }

    /// Capture the space on screen now (in the background), if it has
    /// settled and nothing is moving.
    func capture() {
        let t = now()
        guard enabled, Self.allowed, !busy, !paused(), t - changedAt >= Self.settle,
              t >= heldUntil, touchStore.snapshot().fingers.filter(\.isDown).count < 3
        else { return }
        let space = SpaceModel.activeSpace
        let changes0 = changes
        guard space != 0, let screen = NSScreen.underPointer,
              let id = screen.deviceDescription[NSDeviceDescriptionKey("NSScreenNumber")]
                as? CGDirectDisplayID else { return }
        let aspect = screen.frame.height / max(1, screen.frame.width)
        busy = true
        Task { @MainActor in
            defer { busy = false }
            do {
                let content = try await SCShareableContent.excludingDesktopWindows(
                    false, onScreenWindowsOnly: true)
                guard let display = content.displays.first(where: { $0.displayID == id })
                        ?? content.displays.first else { return }
                let me = content.applications.filter { $0.processID == getpid() }
                let filter = SCContentFilter(display: display, excludingApplications: me,
                                             exceptingWindows: [])
                let cfg = SCStreamConfiguration()
                cfg.width = Self.width
                cfg.height = Int(Double(Self.width) * aspect)
                cfg.showsCursor = false
                let image = try await SCScreenshotManager.captureImage(contentFilter: filter,
                                                                       configuration: cfg)
                // the Mac moved (or began to) while it was taken: not this
                // space's picture
                guard changes == changes0, SpaceModel.activeSpace == space,
                      now() >= heldUntil else { return }
                images[space] = image
            } catch {
                let e = "\(error)"
                if e != lastError { print("preview capture: \(e)") }
                lastError = e
            }
        }
    }

    /// The previews for these spaces: the captured picture, else a sketch.
    func previews(for m: SpaceModel, icons: IconCache) -> [UInt64: CGImage] {
        guard enabled else { return [:] }
        var out: [UInt64: CGImage] = [:]
        for it in m.items {
            out[it.space] = images[it.space] ?? sketch(it, icons: icons)
        }
        return out
    }

    // MARK: sketches

    /// A space never captured: its windows over the wallpaper (cached until
    /// its windows change).
    private func sketch(_ it: SpaceModel.Item, icons: IconCache) -> CGImage? {
        let key = "\(it.space)|" + it.windows.map {
            "\($0.id):\(Int($0.bounds.minX)),\(Int($0.bounds.minY)),\(Int($0.bounds.width))"
        }.joined(separator: ";")
        if let c = sketches[key] { return c }
        guard let screen = NSScreen.underPointer else { return nil }
        let sf = screen.frame
        let w = Self.width, h = Int(Double(w) * sf.height / max(1, sf.width))
        guard let ctx = CGContext(data: nil, width: w, height: h, bitsPerComponent: 8,
                                  bytesPerRow: 0, space: CGColorSpaceCreateDeviceRGB(),
                                  bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue)
        else { return nil }
        let k = Double(w) / sf.width
        // global CG coordinates (y down from the main display's top) -> this
        // picture (y up)
        let mainH = NSScreen.screens.first?.frame.height ?? sf.height
        let top = mainH - sf.maxY
        func box(_ b: CGRect) -> CGRect {
            CGRect(x: (b.minX - sf.minX) * k, y: Double(h) - (b.maxY - top) * k,
                   width: b.width * k, height: b.height * k)
        }
        if it.isDesktop {
            if let wp = wallpaperImage(screen) {
                ctx.draw(wp, in: aspectFill(wp, CGRect(x: 0, y: 0, width: w, height: h)))
            } else {
                ctx.setFillColor(NSColor(white: 0.35, alpha: 1).cgColor)
                ctx.fill(CGRect(x: 0, y: 0, width: w, height: h))
            }
            // the boxes (oldest first: the newest on top), then every window's
            // icon over them, so no app hides under another's box
            let rects = it.windows.map {
                box($0.bounds).intersection(CGRect(x: 0, y: 0, width: w, height: h))
            }
            for r in rects where r.width > 4 && r.height > 4 {
                ctx.saveGState()
                ctx.setShadow(offset: CGSize(width: 0, height: -2), blur: 6,
                              color: NSColor(white: 0, alpha: 0.35).cgColor)
                ctx.addPath(CGPath(roundedRect: r, cornerWidth: 5, cornerHeight: 5, transform: nil))
                ctx.setFillColor(NSColor(white: 0.96, alpha: 0.92).cgColor)
                ctx.fillPath()
                ctx.restoreGState()
            }
            for (win, r) in zip(it.windows, rects) where r.width > 4 && r.height > 4 {
                guard let icon = icons.icon(pid: win.pid) else { continue }
                let s = max(18, min(56, min(r.width, r.height) * 0.45))
                ctx.draw(icon, in: CGRect(x: r.midX - s / 2, y: r.midY - s / 2, width: s, height: s))
            }
        } else {
            ctx.setFillColor(NSColor(white: 0.12, alpha: 1).cgColor)
            ctx.fill(CGRect(x: 0, y: 0, width: w, height: h))
            if let icon = icons.icon(pids: it.apps.map(\.pid)) {
                let s = Double(h) * 0.42
                ctx.draw(icon, in: CGRect(x: Double(w) / 2 - s / 2, y: Double(h) / 2 - s / 2,
                                          width: s, height: s))
            }
        }
        let img = ctx.makeImage()
        sketches[key] = img
        return img
    }

    private func aspectFill(_ img: CGImage, _ r: CGRect) -> CGRect {
        let s = max(r.width / Double(img.width), r.height / Double(img.height))
        let w = Double(img.width) * s, h = Double(img.height) * s
        return CGRect(x: r.midX - w / 2, y: r.midY - h / 2, width: w, height: h)
    }

    /// This screen's wallpaper, small (loaded once per picture file).
    private func wallpaperImage(_ screen: NSScreen) -> CGImage? {
        guard let url = NSWorkspace.shared.desktopImageURL(for: screen) else { return nil }
        if let (u, img) = wallpaper, u == url { return img }
        guard let src = CGImageSourceCreateWithURL(url as CFURL, nil),
              let img = CGImageSourceCreateThumbnailAtIndex(src, 0, [
                kCGImageSourceCreateThumbnailFromImageAlways: true,
                kCGImageSourceThumbnailMaxPixelSize: Self.width * 2,
                kCGImageSourceCreateThumbnailWithTransform: true] as CFDictionary)
        else { return nil }
        wallpaper = (url, img)
        return img
    }
}
