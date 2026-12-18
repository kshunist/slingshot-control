import AppKit
import CoreImage

/// Where the v3.1 HUD is drawn (the Lab's geometry(), node_r(), arc2_r() in
/// LOOK "icons"), in a view's coordinates, y down. Angles: degrees
/// counterclockwise from +x (0 = right, 90 = up), as in NodeLogic.
struct ArcGeometry {
    let ox: Double, oy: Double   // the slingshot (centre of the arcs)
    let R: Double                // the menu's reach (pull = MAX_PULL)
    let S: Double                // pull length -> px
    var r0: Double               // desktop arc, middle of the band (grows in as a pull starts)
    var r2: Double               // window arc
    let w: Double, wOn: Double   // desktop band width, aimed / picked
    let w2: Double               // window band width
    let cursor: Double           // cursor scale
    let previewW: Double         // a space preview's width (F10)
    let k: Double                // the user's HUD size (Settings), 1 = as designed

    /// For a screen (or window) of this size; `origin` = where the view
    /// showing it sits on that screen (the HUD box), so points are local.
    init(_ p: Params, screen: CGSize, origin: CGPoint = .zero, scale: Double = 1) {
        let W = screen.width, H = screen.height
        k = scale
        R = min(H * 0.46, W * 0.36) * scale
        S = R / p.maxPull
        ox = W / 2 - origin.x
        oy = H * 0.58 - origin.y
        // room around the icons (2026-12-06, +12 pt, ring x1.06) rolled back
        // the same day: "too chubby" (user) - the Lab's widths again
        w = (p.arcWidth + p.iconArcExtra + Self.room) * scale
        wOn = (p.arcWidthOn + p.iconArcExtra + Self.room) * scale
        w2 = (p.arc2Width + p.iconArcExtra + Self.room) * scale
        r0 = p.arcRing * R * p.iconRingScale * Self.ringRoom
        r2 = r0 + wOn / 2 + (p.arc2Gap + Self.gap2) * scale + w2 / 2
        cursor = p.cursorScale * scale
        previewW = ArcHUD.previewWidth(screen)
    }

    /// The part of the screen the HUD can draw in (y down): the arcs, their
    /// dots and tiles, and the hand below the centre.
    static func box(_ p: Params, screen: CGSize, scale: Double = 1) -> CGRect {
        let g = ArcGeometry(p, screen: screen, scale: scale)
        // the arcs and the space preview past the desktop arc (F10, if on)
        let reach = max(g.r2 + g.w2 / 2 + 36,
                        PreviewStore.featureOn
                            ? g.r0 + g.wOn / 2 + ArcHUD.previewGap + ArcHUD.previewWidth(screen) + 12 : 0)
        let top = max(0, g.oy - reach), bottom = min(screen.height, g.oy + g.R + 30)
        let left = max(0, g.ox - reach), right = min(screen.width, g.ox + reach)
        return CGRect(x: left, y: top, width: right - left, height: bottom - top).integral
    }

    /// px added to every band's width, and the ring's scale with it (app
    /// only; 0 / 1 since 2026-12-06: tried 12 / 1.06, "too chubby")
    static let room = 0.0, ringRoom = 1.0
    /// pt added between the desktop arc and the window arc (app only,
    /// 2026-12-06: "too close"; the aimed segment's lift took half of ARC2_GAP)
    static let gap2 = 12.0

    var center: CGPoint { CGPoint(x: ox, y: oy) }

    func point(_ a: Double, _ r: Double) -> CGPoint {
        let x = a * .pi / 180
        return CGPoint(x: ox + r * cos(x), y: oy - r * sin(x))
    }

    /// A thick blunt band (the Lab's band(), ref14): radii r -+ width / 2,
    /// angles a0 (left, larger) .. a1, corners rounded by `corner` px.
    func band(r: Double, a0: Double, a1: Double, width: Double, corner: Double) -> CGPath {
        let path = CGMutablePath()
        let lo = min(a0, a1), hi = max(a0, a1)
        guard hi - lo > 0.05, width > 0.5 else { return path }
        let rIn = r - width / 2, rOut = r + width / 2
        let c = min(corner, width / 2 - 0.5, (hi - lo) * .pi / 180 * rIn / 2 - 0.5)
        func edge(_ rr: Double, from: Double, to: Double) -> [CGPoint] {
            let n = max(2, Int(abs(to - from) / 1.0) + 2)
            return (0...n).map { k in point(from + (to - from) * Double(k) / Double(n), rr) }
        }
        if c < 1.0 {
            let pts = edge(rOut, from: hi, to: lo) + edge(rIn, from: lo, to: hi)
            path.addLines(between: pts)
            path.closeSubpath()
            return path
        }
        // the edges without the corner parts, then a rounded corner between
        let dOut = c / rOut * 180 / .pi * 1.2, dIn = c / rIn * 180 / .pi * 1.2
        let outer = edge(rOut, from: hi - dOut, to: lo + dOut)
        let inner = edge(rIn, from: lo + dIn, to: hi - dIn)
        let cOutL = point(hi, rOut), cOutR = point(lo, rOut)
        let cInR = point(lo, rIn), cInL = point(hi, rIn)
        let startPt = CGPoint(x: (cInL.x + cOutL.x) / 2, y: (cInL.y + cOutL.y) / 2)
        path.move(to: startPt)
        path.addArc(tangent1End: cOutL, tangent2End: outer[0], radius: c)
        for q in outer { path.addLine(to: q) }
        path.addArc(tangent1End: cOutR, tangent2End: cInR, radius: c)
        path.addArc(tangent1End: cInR, tangent2End: inner[0], radius: c)
        for q in inner { path.addLine(to: q) }
        path.addArc(tangent1End: cInL, tangent2End: cOutL, radius: c)
        path.closeSubpath()
        return path
    }
}

/// One item of the menu as drawn: a desktop (its number; an app icon per
/// window for the window arc) or a full-screen app (its app icon).
struct HUDItem {
    enum Kind: Equatable { case desktop(Int), app }
    let kind: Kind
    let icon: CGImage?            // app items
    let windowIcons: [CGImage?]   // desktops: one per window, oldest first
    var preview: CGImage? = nil   // how the space looked when last on screen (F10)
    var name: String? = nil       // a full-screen space's app(s), for the name capsule
    var windowNames: [String] = []  // a desktop's windows: their apps

    /// Windows for NodeLogic (an app space counts 1: no window arc).
    var windowCount: Int { if case .desktop = kind { windowIcons.count } else { 1 } }

    var number: String? { if case .desktop(let n) = kind { "\(n)" } else { nil } }

    /// The name capsule's title (2026-12-06 design: Dock-like labels).
    var title: String {
        switch kind {
        case .desktop(let n): "Desktop \(n)"
        case .app: name ?? "Full-screen app"
        }
    }

    /// The items of what SpaceModel read (icons from the running apps).
    @MainActor
    static func from(_ m: SpaceModel, icons: IconCache,
                     previews: [UInt64: CGImage] = [:]) -> [HUDItem] {
        m.items.map { it in
            switch it.kind {
            case .desktop(let n):
                HUDItem(kind: .desktop(n), icon: nil,
                        windowIcons: it.windows.map { icons.icon(pid: $0.pid) },
                        preview: previews[it.space], windowNames: it.windows.map(\.app))
            case .fullScreen:
                HUDItem(kind: .app, icon: icons.icon(pids: it.apps.map(\.pid)),
                        windowIcons: [], preview: previews[it.space], name: it.label)
            }
        }
    }
}

/// App icons, cached. In colour since 2026-12-03 (R2, F10; the app's design
/// is now "as at home on macOS as it can be"); they were grayscale while the
/// HUD was monochrome.
@MainActor
final class IconCache {
    private var byPid: [pid_t: CGImage] = [:]
    private var byPath: [String: CGImage] = [:]

    func icon(pid: pid_t) -> CGImage? {
        if let c = byPid[pid] { return c }
        guard let img = NSRunningApplication(processIdentifier: pid)?.icon,
              let g = Self.image(img) else { return nil }
        byPid[pid] = g
        return g
    }

    private var byPair: [String: CGImage] = [:]

    /// A full-screen space's icon: one app, or for split view both apps' icons
    /// overlapping (left app top-left, right app bottom-right; 2026-12-06,
    /// split view showed only its first app).
    func icon(pids: [pid_t]) -> CGImage? {
        guard let first = pids.first else { return nil }
        guard pids.count >= 2 else { return icon(pid: first) }
        let key = "\(pids[0])|\(pids[1])"
        if let c = byPair[key] { return c }
        guard let a = icon(pid: pids[0]) else { return icon(pid: pids[1]) }
        guard let b = icon(pid: pids[1]) else { return a }
        guard let g = Self.pair(a, b) else { return a }
        byPair[key] = g
        return g
    }

    /// Two icons in one square image, each 72% of it, overlapping on the diagonal.
    static func pair(_ a: CGImage, _ b: CGImage, size: Int = 128) -> CGImage? {
        let n = Double(size), s = n * 0.72
        guard let ctx = CGContext(data: nil, width: size, height: size, bitsPerComponent: 8,
                                  bytesPerRow: 0, space: CGColorSpaceCreateDeviceRGB(),
                                  bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue)
        else { return nil }
        ctx.interpolationQuality = .high
        ctx.draw(a, in: CGRect(x: 0, y: n - s, width: s, height: s))      // top-left (y up)
        ctx.setShadow(offset: CGSize(width: 0, height: -1), blur: 3,
                      color: CGColor(gray: 0, alpha: 0.35))
        ctx.draw(b, in: CGRect(x: n - s, y: 0, width: s, height: s))      // bottom-right, in front
        return ctx.makeImage()
    }

    /// An app's icon by its path (render tests).
    func icon(app path: String) -> CGImage? {
        if let c = byPath[path] { return c }
        guard let g = Self.image(NSWorkspace.shared.icon(forFile: path)) else { return nil }
        byPath[path] = g
        return g
    }

    private static let ci = CIContext()

    /// The icon as an image about size px (the HUD draws it at up to ~50 pt).
    static func image(_ image: NSImage, size: Int = 128) -> CGImage? {
        var rect = NSRect(x: 0, y: 0, width: size, height: size)
        return image.cgImage(forProposedRect: &rect, context: nil, hints: nil)
    }

    /// The icon without colour (saturation 0, alpha kept), about size px.
    static func gray(_ image: NSImage, size: Int = 96) -> CGImage? {
        var rect = NSRect(x: 0, y: 0, width: size, height: size)
        guard let cg = image.cgImage(forProposedRect: &rect, context: nil, hints: nil)
        else { return nil }
        let out = CIImage(cgImage: cg).applyingFilter(
            "CIColorControls", parameters: [kCIInputSaturationKey: 0.0])
        return ci.createCGImage(out, from: out.extent)
    }
}

// easeOut(p) = 1 - (1 - p)^3: defined in HUDView.swift (the same in v1 and the Lab)
