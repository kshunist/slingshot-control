import AppKit

/// The v3.1 HUD on screen (A4, 2026-12-02): one AppKit glass view
/// (NSGlassEffectView, clear) per band, masked to the band's shape, and a
/// drawn layer on top for the tiles, dots and cursor. Monochrome: the glass
/// takes its colour from the screen behind; aimed / picked bands get a white
/// tint. No darkening behind (user, 2026-12-02).
///
/// `flat` draws the bands as translucent fills instead of glass: offscreen
/// renders (glass is composited on screen only) and older macOS.
///
/// Why AppKit glass: SwiftUI's glassEffect came out heavily frosted in this
/// panel, which never becomes key; NSGlassEffectView did not
/// (--glass-compare). Its layer counts y up, so band paths (y down) are
/// flipped into it (the arc came out upside down at first).
@MainActor
final class ArcHUDView: NSView {
    override var isFlipped: Bool { true }

    let flat: Bool
    private var bands: [BandView] = []
    private var windows: [BandView] = []
    private let neck: BandView
    private let capsule: NameCapsule
    private let overlay = HUDOverlayView()

    init(frame: NSRect, flat: Bool) {
        self.flat = flat
        neck = BandView(frame: NSRect(origin: .zero, size: frame.size), flat: flat)
        capsule = NameCapsule(flat: flat)
        super.init(frame: frame)
        wantsLayer = true
        overlay.frame = bounds
        overlay.autoresizingMask = [.width, .height]
        addSubview(overlay)
        // bands and window slices (pooled) < the neck < the name capsule < tiles, cursor
        addSubview(capsule, positioned: .below, relativeTo: overlay)
        neck.autoresizingMask = [.width, .height]
        addSubview(neck, positioned: .below, relativeTo: capsule)
    }

    required init?(coder: NSCoder) { fatalError() }

    private func pool(_ list: inout [BandView], _ n: Int) {
        while list.count < n {
            let b = BandView(frame: bounds, flat: flat)
            b.autoresizingMask = [.width, .height]
            addSubview(b, positioned: .below, relativeTo: neck)
            list.append(b)
        }
    }

    func render(_ f: HUDFrame) {
        CATransaction.begin()
        CATransaction.setDisableActions(true)
        alphaValue = f.alpha
        pool(&bands, f.bands.count)
        pool(&windows, f.windows.count)
        for (k, b) in bands.enumerated() {
            b.show(k < f.bands.count ? f.bands[k] : nil, height: bounds.height)
        }
        for (k, b) in windows.enumerated() {
            b.show(k < f.windows.count ? f.windows[k] : nil, height: bounds.height)
        }
        neck.show(f.neck.map { HUDFrame.Band(item: -1, path: $0, style: .aimed) }, height: bounds.height)
        capsule.show(f.name)
        overlay.show(f)
        CATransaction.commit()
    }
}

/// One band: clear glass masked to its path (or a flat fill).
@MainActor
final class BandView: NSView {
    override var isFlipped: Bool { true }
    private let inner: NSView
    private let isGlass: Bool
    private let shape = CAShapeLayer()
    private let edge = CAShapeLayer()   // flat: a hairline outline
    /// 2026-12-06 (user: "grey, not clear enough"): a light rim over the
    /// glass, as Liquid Glass catches light at its edge; in a view of its own
    /// that counts y up like `inner`, so the same path fits
    private let rimView = NSView()
    private let rim = CAShapeLayer()

    init(frame: NSRect, flat: Bool) {
        var glass = false
        if !flat, #available(macOS 26, *) {
            let g = NSGlassEffectView(frame: NSRect(origin: .zero, size: frame.size))
            g.style = .clear
            inner = g
            glass = true
        } else {
            inner = NSView(frame: NSRect(origin: .zero, size: frame.size))
        }
        isGlass = glass
        super.init(frame: frame)
        inner.autoresizingMask = [.width, .height]
        inner.wantsLayer = true
        if isGlass {
            inner.layer?.mask = shape
        } else {
            inner.layer?.addSublayer(shape)
            edge.fillColor = nil
            edge.lineWidth = 1
            inner.layer?.addSublayer(edge)
        }
        addSubview(inner)
        rimView.frame = NSRect(origin: .zero, size: frame.size)
        rimView.autoresizingMask = [.width, .height]
        rimView.wantsLayer = true
        rim.fillColor = nil
        rim.lineWidth = 1.2
        rim.strokeColor = NSColor(white: 1, alpha: 0.42).cgColor
        rimView.layer?.addSublayer(rim)
        if isGlass { addSubview(rimView) }
        isHidden = true
    }

    required init?(coder: NSCoder) { fatalError() }

    private var lastPath: CGPath?
    private var lastStyle: HUDFrame.Style?
    private var lastLook: String?   // Settings: glass strength and highlight

    /// Only what changed is set: a new mask path or tint makes the glass
    /// render again (2026-12-02, CPU: unchanged bands were re-set every frame).
    func show(_ b: HUDFrame.Band?, height: Double) {
        guard let b, let path = b.path else {
            if !isHidden { isHidden = true }
            return
        }
        if isHidden { isHidden = false }
        if lastPath != path {
            lastPath = path
            // into the inner view, which counts y up (band views stay as large
            // as the HUD: sizing each to its band every frame cost the app more
            // and did not lower the window server's load, 2026-12-02)
            var t = CGAffineTransform(translationX: 0, y: height).scaledBy(x: 1, y: -1)
            let p = inner.isFlipped ? path : (path.copy(using: &t) ?? path)
            shape.path = p
            if !isGlass { edge.path = p } else { rim.path = p }
        }
        let set = AppSettings.shared
        let look = "\(set.glass) \(set.highlight.rawValue)"
        guard lastStyle != b.style || lastLook != look else { return }
        lastStyle = b.style
        lastLook = look
        // aimed / picked take the user's accent colour (System Settings ›
        // Appearance), as macOS marks a selection, or white (Settings); the
        // current space a faint white (2026-12-06; it was white for all)
        let accent = set.accentColor
        let idleGlass = set.glass  // how strong a resting band's glass is (1 = full)
        let tint: NSColor? = switch b.style {
        case .picked: accent.withAlphaComponent(0.55)
        case .aimed: accent.withAlphaComponent(0.32)
        case .current: NSColor.white.withAlphaComponent(0.12)
        case .idle, .faded: nil
        }
        // clearer glass (2026-12-06): the resting bands let more of the screen
        // through (the glass at part strength), the aimed one full
        inner.alphaValue = switch b.style {
        case .faded: idleGlass * 0.5
        case .idle: idleGlass
        case .current: min(1, idleGlass + 0.18)
        case .aimed, .picked: 1
        }
        rim.strokeColor = NSColor(white: 1, alpha: b.style == .faded ? 0.18
                                  : b.style == .idle ? 0.38 : 0.55).cgColor
        if #available(macOS 26, *), let g = inner as? NSGlassEffectView {
            g.tintColor = tint
        } else {  // flat: a translucent white band, the accent when aimed
            let fill: NSColor = switch b.style {
            case .picked: accent.withAlphaComponent(0.70)
            case .aimed: accent.withAlphaComponent(0.45)
            case .current: NSColor(white: 1, alpha: 0.30)
            case .idle, .faded: NSColor(white: 1, alpha: 0.16)
            }
            shape.fillColor = fill.cgColor
            edge.strokeColor = NSColor(white: 1, alpha: 0.45).cgColor
        }
    }
}

/// What letting go now does, in one capsule inside the arc (2026-12-06,
/// as the Dock labels the icon under the pointer): the name only since
/// 2026-12-06 - "Desktop 4", an app's name, a window's app, or "Cancel".
/// Regular (not clear) glass so the text reads over any screen; its label
/// colours follow the glass's light or dark look.
@MainActor
final class NameCapsule: NSView {
    override var isFlipped: Bool { true }
    private let back: NSView
    private let title = NSTextField(labelWithString: "")
    private let detail = NSTextField(labelWithString: "")
    private let content = FlippedView()   // the two lines, placed by hand
    private let isGlass: Bool

    init(flat: Bool) {
        title.font = .systemFont(ofSize: 15, weight: .semibold)
        detail.font = .systemFont(ofSize: 11.5, weight: .regular)
        for t in [title, detail] {
            t.alignment = .center
            t.lineBreakMode = .byTruncatingTail
        }
        content.addSubview(title)
        content.addSubview(detail)
        var glass = false
        if !flat, #available(macOS 26, *) {
            let g = NSGlassEffectView()
            g.style = .regular
            g.contentView = content
            back = g
            glass = true
            title.textColor = .labelColor
            detail.textColor = .secondaryLabelColor
        } else {
            back = NSView()
            back.wantsLayer = true
            back.layer?.backgroundColor = NSColor(white: 0.13, alpha: 0.80).cgColor
            back.layer?.borderColor = NSColor(white: 1, alpha: 0.18).cgColor
            back.layer?.borderWidth = 0.5
            back.addSubview(content)
            title.textColor = .white
            detail.textColor = NSColor(white: 1, alpha: 0.68)
        }
        isGlass = glass
        super.init(frame: .zero)
        addSubview(back)
        isHidden = true
    }

    required init?(coder: NSCoder) { fatalError() }

    func show(_ n: HUDFrame.Name?) {
        guard let n else {
            if !isHidden { isHidden = true }
            return
        }
        if title.stringValue != n.title || detail.stringValue != (n.detail ?? "") || detail.isHidden != (n.detail == nil) {
            title.stringValue = n.title
            detail.stringValue = n.detail ?? ""
            detail.isHidden = n.detail == nil
            // laid out by hand (a stack view left out its insets here)
            // the cells' own sizes, plus a little: a label draws 2 pt inside its frame
            let t = NSSize(width: title.cell!.cellSize.width + 6, height: title.cell!.cellSize.height)
            let d = n.detail == nil ? .zero
                : NSSize(width: detail.cell!.cellSize.width + 6, height: detail.cell!.cellSize.height)
            let padX = 18.0, padY = 7.0, gap = n.detail == nil ? 0 : 1.0
            let h = ceil(padY * 2 + t.height + gap + d.height)
            let w = ceil(min(440, max(max(t.width, d.width) + 2 * padX, h * 1.8)))
            let r = min(h / 2, 17)
            setFrameSize(NSSize(width: w, height: h))
            back.frame = NSRect(x: 0, y: 0, width: w, height: h)
            content.frame = back.bounds
            title.frame = NSRect(x: padX, y: padY, width: w - 2 * padX, height: ceil(t.height))
            detail.frame = NSRect(x: padX, y: padY + ceil(t.height) + gap, width: w - 2 * padX,
                                  height: ceil(d.height))
            if #available(macOS 26, *), isGlass, let g = back as? NSGlassEffectView {
                g.cornerRadius = r
            } else {
                back.layer?.cornerRadius = r
            }
        }
        let o = NSPoint(x: (n.at.x - frame.width / 2).rounded(), y: (n.at.y - frame.height / 2).rounded())
        if frame.origin != o { setFrameOrigin(o) }
        if isHidden { isHidden = false }
    }
}

/// Tiles, dots, labels and the cursor over the glass, as Core Animation
/// layers (2026-12-02, CPU: drawing them into one large view every frame
/// took most of the app's 37 %). Tiles and labels are images made once and
/// cached; dots and the cursor are shape layers whose paths change.
@MainActor
final class HUDOverlayView: NSView {
    override var isFlipped: Bool { true }

    static let ink = NSColor(srgbRed: 0x23 / 255, green: 0x23 / 255, blue: 0x26 / 255, alpha: 1)

    private var tiles: [CALayer] = []
    private var images: [String: CGImage] = [:]
    private let dotHalo = CAShapeLayer(), dotsBright = CAShapeLayer()
    private let dotsMid = CAShapeLayer(), dotsFaded = CAShapeLayer(), dotsAccent = CAShapeLayer()
    private let dead = CAShapeLayer(), centre = CAShapeLayer()
    private let handHalo = CAShapeLayer(), hand = CAShapeLayer()
    private let aimHalo = CAShapeLayer(), aim = CAShapeLayer()
    private let balls = [CAShapeLayer(), CAShapeLayer(), CAShapeLayer()]
    private let ring = CAShapeLayer()
    private var scale: CGFloat { window?.backingScaleFactor ?? 2 }
    private let previewFrame = CALayer()     // shadow + hairline
    private let previewImage = CALayer()     // the picture, round corners

    override init(frame: NSRect) {
        super.init(frame: frame)
        wantsLayer = true
        let halo = NSColor(white: 0, alpha: 0.30).cgColor
        dotHalo.fillColor = NSColor(white: 0, alpha: 0.38).cgColor
        dotsBright.fillColor = NSColor(white: 1, alpha: 0.95).cgColor
        dotsMid.fillColor = NSColor(white: 1, alpha: 0.7).cgColor
        dotsFaded.fillColor = NSColor(white: 1, alpha: 0.35).cgColor
        // 2026-12-07 (user: "too strong"): a faint dashed ring, not a solid line
        dead.fillColor = nil
        dead.strokeColor = NSColor(white: 1, alpha: 0.28).cgColor
        dead.lineWidth = 1.0
        dead.lineCap = .round
        dead.lineDashPattern = [3, 5]
        for l in [handHalo, aimHalo] {
            l.fillColor = nil
            l.strokeColor = halo
            l.lineCap = .round
            l.lineJoin = .round
        }
        for l in [hand, aim] {
            l.fillColor = nil
            l.lineCap = .round
        }
        aimHalo.lineDashPattern = [4, 6]
        aim.lineDashPattern = [4, 6]
        ring.fillColor = nil
        // the space preview (F10): under everything else, like a window
        previewFrame.cornerRadius = 9
        previewFrame.shadowColor = NSColor.black.cgColor
        previewFrame.shadowOpacity = 0.45
        previewFrame.shadowRadius = 10
        previewFrame.shadowOffset = CGSize(width: 0, height: -3)
        previewFrame.borderColor = NSColor(white: 1, alpha: 0.35).cgColor
        previewFrame.borderWidth = 1
        previewFrame.isHidden = true
        previewImage.cornerRadius = 9
        previewImage.masksToBounds = true
        previewImage.contentsGravity = .resizeAspectFill
        previewFrame.addSublayer(previewImage)
        layer?.addSublayer(previewFrame)
        for l in [dotHalo, dotsFaded, dotsMid, dotsBright, dotsAccent, dead, centre, handHalo, hand,
                  aimHalo, aim, ring] + balls {
            layer?.addSublayer(l)
        }
    }

    required init?(coder: NSCoder) { fatalError() }

    private func circle(_ p: CGPoint, _ r: Double, into path: CGMutablePath) {
        path.addEllipse(in: CGRect(x: p.x - r, y: p.y - r, width: 2 * r, height: 2 * r))
    }

    func show(_ f: HUDFrame) {
        if let (img, r, a) = f.preview {
            if previewImage.contents == nil || (previewImage.contents as! CGImage) !== img {
                previewImage.contents = img
            }
            previewFrame.frame = r
            previewImage.frame = CGRect(origin: .zero, size: r.size)
            previewFrame.shadowPath = CGPath(roundedRect: previewFrame.bounds, cornerWidth: 9,
                                             cornerHeight: 9, transform: nil)
            previewFrame.opacity = Float(a)
            previewFrame.isHidden = false
        } else if !previewFrame.isHidden {
            previewFrame.isHidden = true
        }
        // dots, by brightness
        let halo = CGMutablePath(), bright = CGMutablePath(), mid = CGMutablePath(), faded = CGMutablePath()
        let accent = CGMutablePath()
        for d in f.dots {
            circle(d.at, d.r + 0.8, into: halo)
            switch d.style {
            case .aimed: circle(d.at, d.r, into: bright)
            case .picked: circle(d.at, d.r, into: accent)   // the slice a click opens
            case .faded: circle(d.at, d.r, into: faded)
            default: circle(d.at, d.r, into: mid)
            }
        }
        dotHalo.path = halo
        dotsBright.path = bright
        dotsMid.path = mid
        dotsFaded.path = faded
        dotsAccent.path = accent
        dotsAccent.fillColor = AppSettings.shared.accentColor.cgColor
        // tiles and "+N" labels: cached images on reused layers
        var k = 0
        for t in f.tiles {
            place(k, image(for: t), at: t.at, alpha: 1)
            k += 1
        }
        for l in f.labels {
            place(k, label(l), at: l.at, alpha: 1)
            k += 1
        }
        for j in k..<tiles.count where !tiles[j].isHidden { tiles[j].isHidden = true }
        // the slingshot
        let cs = 1.4, lw = 2 * (1 + (cs - 1) / 2)
        let white = NSColor(white: 1, alpha: f.inkOn ? 1 : 0.7).cgColor
        // the cancel ring: only while nothing is aimed
        if let (c, r) = f.deadZone {
            dead.path = CGPath(ellipseIn: CGRect(x: c.x - r, y: c.y - r, width: 2 * r, height: 2 * r),
                               transform: nil)
            // inside it after a pull: lit, "let go here = cancel" (F11)
            // (2026-12-07: softer when armed too; the "Cancel" capsule says it)
            dead.strokeColor = NSColor(white: 1, alpha: f.cancelArmed ? 0.55 : 0.28).cgColor
            dead.lineWidth = f.cancelArmed ? 1.5 : 1.0
            dead.fillColor = f.cancelArmed ? NSColor(white: 1, alpha: 0.04).cgColor : nil
            centre.path = CGPath(ellipseIn: CGRect(x: c.x - 3.5, y: c.y - 3.5, width: 7, height: 7),
                                 transform: nil)
            centre.fillColor = NSColor(white: 1, alpha: f.centerOn ? 0.95 : 0.55).cgColor
        }
        dead.isHidden = !f.ringOn
        centre.isHidden = false
        // the hand's line as a rubber band (2026-12-06, user: the line must
        // stay - without it the aim is hard to read - but look better): it
        // tapers from the hand to a thread at the centre, and thins as it
        // stretches past the aim's knee (f.stretch); OpenStyle.band thickens
        // it as before (f.tension). A hairline halo keeps it on light screens.
        let c = f.deadZone?.0 ?? .zero
        let band = CGMutablePath(), stones = CGMutablePath()
        if let h = f.hand, hypot(h.x - c.x, h.y - c.y) > 3 {
            let dx = h.x - c.x, dy = h.y - c.y, d = hypot(dx, dy)
            let nx = -dy / d, ny = dx / d
            let w0 = 1.4, w1 = 5.0 - 2.2 * f.stretch + 3.0 * f.tension
            band.addLines(between: [
                CGPoint(x: c.x + nx * w0 / 2, y: c.y + ny * w0 / 2),
                CGPoint(x: h.x + nx * w1 / 2, y: h.y + ny * w1 / 2),
                CGPoint(x: h.x - nx * w1 / 2, y: h.y - ny * w1 / 2),
                CGPoint(x: c.x - nx * w0 / 2, y: c.y - ny * w0 / 2)])
            band.closeSubpath()
            // the pouch at the band's end (2026-12-06, user: the ball was too
            // big): a small capsule across the band, as a slingshot's pouch
            let len = 11.0 * (1 + 0.3 * f.tension), thick = 4.5
            let ang = atan2(ny, nx)
            var t = CGAffineTransform(translationX: h.x, y: h.y).rotated(by: ang)
            stones.addPath(CGPath(roundedRect: CGRect(x: -len / 2, y: -thick / 2, width: len, height: thick),
                                  cornerWidth: thick / 2, cornerHeight: thick / 2, transform: &t))
        }
        // the aim: a small dot where it points, no dashed line to it
        if let a = f.aim { circle(a, 4.5, into: stones) }
        hand.path = band
        hand.fillColor = NSColor(white: 1, alpha: f.inkOn ? 0.95 : 0.7).cgColor
        hand.strokeColor = nil
        handHalo.path = band
        handHalo.lineWidth = 1.5
        aimHalo.path = nil
        aim.path = nil
        // the hand's stone and the aim dot: white, an accent glow once aimed
        balls[0].path = stones
        balls[0].fillColor = white
        balls[0].shadowColor = (f.inkOn ? AppSettings.shared.accentColor : NSColor.black).cgColor
        balls[0].shadowOpacity = f.inkOn ? 0.9 : 0.35
        balls[0].shadowRadius = f.inkOn ? 5 : 1.5
        balls[0].shadowOffset = .zero
        ring.path = nil
        ring.lineWidth = lw
        ring.strokeColor = white
        // after a release: the flying ball (three, fading) and the arrival ring
        for (j, l) in balls.dropFirst().enumerated() {
            let p = CGMutablePath()
            var o = 0.0
            for (idx, b) in f.balls.enumerated() where idx % 2 == j {
                circle(b.0, b.1, into: p)
                o = max(o, b.2)
            }
            l.path = p
            l.fillColor = NSColor(white: 1, alpha: o).cgColor
        }
        if let (p, r, o) = f.ring {
            let extra = CGMutablePath()
            circle(p, r, into: extra)
            ring.path = extra
            ring.strokeColor = NSColor(white: 1, alpha: o).cgColor
        }
    }

    private func place(_ k: Int, _ image: CGImage?, at p: CGPoint, alpha: Double) {
        while tiles.count <= k {
            let l = CALayer()
            l.contentsGravity = .resizeAspect
            layer?.addSublayer(l)
            tiles.append(l)
        }
        let l = tiles[k]
        guard let image else { l.isHidden = true; return }
        if l.contents == nil || (l.contents as! CGImage) !== image { l.contents = image }
        l.contentsScale = scale
        let w = Double(image.width) / scale, h = Double(image.height) / scale
        l.bounds = CGRect(x: 0, y: 0, width: w, height: h)
        l.position = p
        if l.isHidden { l.isHidden = false }
    }

    /// A tile's image: a number on a light rounded tile, or a grayscale app
    /// icon; made once per look.
    private func image(for t: HUDFrame.Tile) -> CGImage? {
        let faded = t.style == .faded
        let iconID = t.icon.map { "\(ObjectIdentifier($0).hashValue)" } ?? ""
        let key = "t|\(t.text ?? "")|\(iconID)|\(t.size)|\(t.bold)|\(faded)|\(t.style == .idle)"
        if let c = images[key] { return c }
        let s = t.size, pad = t.icon != nil ? s * 0.10 : 0
        let img = render(CGSize(width: s + 2 * pad, height: s + 2 * pad)) { ctx, size in
            let rect = CGRect(x: pad, y: pad, width: s, height: s)
            if let icon = t.icon {  // as the Dock draws them: a soft shadow under
                ctx.setAlpha(faded ? 0.45 : 1)
                ctx.setShadow(offset: CGSize(width: 0, height: -1.5), blur: 4,
                              color: NSColor(white: 0, alpha: 0.35).cgColor)
                ctx.draw(icon, in: rect.insetBy(dx: -s * 0.06, dy: -s * 0.06))
                return
            }
            ctx.addPath(CGPath(roundedRect: rect, cornerWidth: 7, cornerHeight: 7, transform: nil))
            ctx.setFillColor(NSColor(white: 1, alpha: faded ? 0.40 : t.style == .idle ? 0.82 : 0.95).cgColor)
            ctx.fillPath()
            guard let text = t.text else { return }
            let font = NSFont.systemFont(ofSize: max(8, s * 0.52), weight: t.bold ? .bold : .medium)
            let color = faded ? NSColor(white: 0.25, alpha: 0.6) : Self.ink
            Self.text(text, font: font, color: color, shadow: false, center: CGPoint(x: size.width / 2, y: size.height / 2))
        }
        images[key] = img
        return img
    }

    private func label(_ l: HUDFrame.Label) -> CGImage? {
        let faded = l.style == .faded
        let key = "l|\(l.text)|\(faded)"
        if let c = images[key] { return c }
        let font = NSFont.systemFont(ofSize: 13, weight: .bold)
        let size = NSAttributedString(string: l.text, attributes: [.font: font]).size()
        let img = render(CGSize(width: size.width + 8, height: size.height + 8)) { _, sz in
            Self.text(l.text, font: font, color: NSColor(white: 1, alpha: faded ? 0.4 : 0.95),
                      shadow: true, center: CGPoint(x: sz.width / 2, y: sz.height / 2))
        }
        images[key] = img
        return img
    }

    private static func text(_ s: String, font: NSFont, color: NSColor, shadow: Bool, center: CGPoint) {
        var attrs: [NSAttributedString.Key: Any] = [.font: font, .foregroundColor: color]
        if shadow {
            let sh = NSShadow()
            sh.shadowColor = NSColor(white: 0, alpha: 0.55)
            sh.shadowBlurRadius = 3
            attrs[.shadow] = sh
        }
        let str = NSAttributedString(string: s, attributes: attrs)
        let size = str.size()
        str.draw(at: CGPoint(x: center.x - size.width / 2, y: center.y - size.height / 2))
    }

    /// An image of this size (points) at the screen's scale, drawn y down.
    private func render(_ size: CGSize, _ draw: (CGContext, CGSize) -> Void) -> CGImage? {
        let sc = scale
        guard let ctx = CGContext(data: nil, width: Int(ceil(size.width * sc)),
                                  height: Int(ceil(size.height * sc)), bitsPerComponent: 8,
                                  bytesPerRow: 0, space: CGColorSpaceCreateDeviceRGB(),
                                  bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue)
        else { return nil }
        ctx.scaleBy(x: sc, y: sc)
        NSGraphicsContext.saveGraphicsState()
        NSGraphicsContext.current = NSGraphicsContext(cgContext: ctx, flipped: false)
        draw(ctx, size)
        NSGraphicsContext.restoreGraphicsState()
        return ctx.makeImage()
    }
}
