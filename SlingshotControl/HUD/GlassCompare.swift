import AppKit
import SwiftUI

/// `--glass-compare [S]` (2026-12-02): why the glass spike showed nothing of
/// the screen behind it. Four windows side by side, one way to draw glass in
/// each, S seconds (default 60), then the app quits:
///
///   A  top left      SwiftUI glassEffect in the HUD's overlay panel (as the spike)
///   B  top right     AppKit NSGlassEffectView in the same kind of panel
///                    (a rounded pill, and one masked to an arc band)
///   C  bottom left   SwiftUI glassEffect in an ordinary active window (key,
///                    normal level) - is it the panel's state?
///   D  bottom right  NSVisualEffectView, behind-window blur, in the overlay
///                    panel (the pre-26 material; refraction-free fallback)
///
/// A and B also carry a coloured stripe inside their own window, behind the
/// left bands: glass that bends the stripe but not the desktop samples its
/// own window only. Put a busy, colourful window behind all four first.
@MainActor
enum GlassCompare {
    private static var windows: [NSWindow] = []   // kept alive until exit

    static func run(seconds: Double) throws {
        guard #available(macOS 26, *) else { throw GlassTest.Unavailable() }
        guard let screen = NSScreen.underPointer else { return }
        let v = screen.visibleFrame, gap = 24.0
        let w = (v.width - 3 * gap) / 2, h = (v.height - 3 * gap) / 2
        func quad(_ col: Int, _ row: Int) -> NSRect {  // row 0 = top
            NSRect(x: v.minX + gap + Double(col) * (w + gap),
                   y: v.minY + gap + Double(1 - row) * (h + gap), width: w, height: h)
        }

        // A: SwiftUI glass, overlay panel
        let a = OverlayPanel(screen: screen) {
            CompareSwiftUI(title: "A  SwiftUI glassEffect · overlay panel", stripe: true)
        }
        a.setFrame(quad(0, 0), display: true)

        // B: AppKit NSGlassEffectView, overlay panel
        let b = OverlayPanel(screen: screen) { EmptyView() }
        b.setFrame(quad(1, 0), display: true)
        b.contentView = appKitGlass(size: quad(1, 0).size)

        // C: SwiftUI glass, ordinary key window
        let c = KeyWindow(contentRect: quad(0, 1), styleMask: [.borderless],
                          backing: .buffered, defer: false)
        c.isOpaque = false
        c.backgroundColor = .clear
        c.hasShadow = false
        c.level = .normal
        c.contentView = NSHostingView(rootView: CompareSwiftUI(
            title: "C  SwiftUI glassEffect · ordinary active window", stripe: false))

        // D: classic behind-window material, overlay panel
        let d = OverlayPanel(screen: screen) { EmptyView() }
        d.setFrame(quad(1, 1), display: true)
        d.contentView = visualEffect(size: quad(1, 1).size)

        for p in [a, b, d] { p.orderFrontRegardless() }
        NSApp.activate()
        c.makeKeyAndOrderFront(nil)
        windows = [a, b, c, d]
        print("glass compare: A (top left) SwiftUI/panel, B (top right) NSGlassEffectView/panel, "
              + "C (bottom left) SwiftUI/active window, D (bottom right) NSVisualEffectView/panel; "
              + "\(Int(seconds)) s")
        Task {
            try? await Task.sleep(for: .seconds(seconds))
            exit(0)
        }
    }

    // MARK: shapes shared by all four

    /// Six arc bands across the upper half, the third one "aimed".
    static func bands(in size: CGSize) -> [(band: Band, aimed: Bool)] {
        let c = CGPoint(x: size.width / 2, y: size.height * 0.86)
        let r = min(size.width * 0.40, size.height * 0.62)
        return (0..<6).map { k in
            let a0 = 180 - Double(k) * 30, aimed = k == 2
            return (Band(c: c, r: r, w: aimed ? 56 : 46, a0: a0 - 1.5, a1: a0 - 28.5), aimed)
        }
    }

    static func stripe(in size: CGSize) -> CGRect {
        CGRect(x: size.width * 0.10, y: size.height * 0.08, width: size.width * 0.22,
               height: size.height * 0.84)
    }

    // MARK: B

    @available(macOS 26, *)
    private static func appKitGlass(size: CGSize) -> NSView {
        let root = FlippedView(frame: NSRect(origin: .zero, size: size))
        let stripeView = NSHostingView(rootView: StripeView())
        stripeView.frame = stripe(in: size)
        root.addSubview(stripeView)

        let container = NSGlassEffectContainerView(frame: root.bounds)
        let content = FlippedView(frame: root.bounds)
        container.contentView = content
        container.spacing = 10
        // a plain rounded glass pill (no mask): does the panel show anything?
        let pill = NSGlassEffectView(frame: NSRect(x: size.width * 0.30, y: size.height * 0.10,
                                                   width: size.width * 0.40, height: 64))
        pill.cornerRadius = 32
        content.addSubview(pill)
        // glass masked to each arc band (the HUD's shape)
        for (band, aimed) in bands(in: size) {
            let g = NSGlassEffectView(frame: root.bounds)
            if aimed { g.tintColor = NSColor.white.withAlphaComponent(0.35) }
            g.wantsLayer = true
            let mask = CAShapeLayer()
            var flip = CGAffineTransform(translationX: 0, y: root.bounds.height).scaledBy(x: 1, y: -1)
            mask.path = band.path(in: root.bounds).cgPath.copy(using: &flip)  // glass view: y up
            g.layer?.mask = mask
            content.addSubview(g)
        }
        root.addSubview(container)
        let label = NSHostingView(rootView: CompareLabel(
            title: "B  NSGlassEffectView · overlay panel (pill + masked bands)"))
        label.frame = NSRect(x: 0, y: size.height - 56, width: size.width, height: 56)
        root.addSubview(label)
        return root
    }

    // MARK: D

    private static func visualEffect(size: CGSize) -> NSView {
        let root = FlippedView(frame: NSRect(origin: .zero, size: size))
        let fx = NSVisualEffectView(frame: root.bounds)
        fx.material = .hudWindow
        fx.blendingMode = .behindWindow
        fx.state = .active
        let shapes = bands(in: size).map { $0.band.path(in: root.bounds).cgPath }
        fx.maskImage = NSImage(size: size, flipped: true) { _ in
            NSColor.black.setFill()
            for p in shapes { NSBezierPath(cgPath: p).fill() }
            return true
        }
        root.addSubview(fx)
        let label = NSHostingView(rootView: CompareLabel(
            title: "D  NSVisualEffectView behind-window blur · overlay panel"))
        label.frame = NSRect(x: 0, y: size.height - 56, width: size.width, height: 56)
        root.addSubview(label)
        return root
    }
}

/// A borderless window that can still be key (C: an ordinary active window).
final class KeyWindow: NSWindow {
    override var canBecomeKey: Bool { true }
    override var canBecomeMain: Bool { true }
}

final class FlippedView: NSView {
    override var isFlipped: Bool { true }
}

struct StripeView: View {
    var body: some View {
        LinearGradient(colors: [.red, .orange, .yellow, .green, .blue, .purple],
                       startPoint: .top, endPoint: .bottom)
            .overlay(Text("in-window\nstripe").font(.system(size: 13, weight: .bold))
                .foregroundStyle(.white).multilineTextAlignment(.center))
    }
}

struct CompareLabel: View {
    let title: String
    var body: some View {
        VStack {
            Spacer()
            Text(title)
                .font(.system(size: 14, weight: .semibold))
                .foregroundStyle(.white)
                .padding(.horizontal, 12).padding(.vertical, 6)
                .background(Capsule().fill(.black.opacity(0.65)))
        }
        .frame(maxWidth: .infinity)
        .padding(.bottom, 10)
    }
}

/// A and C: SwiftUI glass bands (and in A an in-window stripe behind them).
@available(macOS 26, *)
struct CompareSwiftUI: View {
    let title: String
    let stripe: Bool
    @Namespace private var ns

    var body: some View {
        GeometryReader { geo in
            let size = geo.size
            ZStack(alignment: .topLeading) {
                if stripe {
                    let r = GlassCompare.stripe(in: size)
                    StripeView().frame(width: r.width, height: r.height)
                        .offset(x: r.minX, y: r.minY)
                }
                GlassEffectContainer(spacing: 10) {
                    ZStack {
                        ForEach(Array(GlassCompare.bands(in: size).enumerated()), id: \.offset) { k, b in
                            Color.clear
                                .glassEffect(b.aimed ? .regular.tint(.white.opacity(0.35)) : .regular,
                                             in: b.band)
                                .glassEffectID(k, in: ns)
                        }
                        Color.clear
                            .glassEffect(.regular, in: RoundedRectangle(cornerRadius: 32)
                                .path(in: CGRect(x: size.width * 0.30, y: size.height * 0.10,
                                                 width: size.width * 0.40, height: 64)))
                    }
                }
                .frame(width: size.width, height: size.height)
                CompareLabel(title: title).frame(width: size.width, height: size.height)
            }
        }
        .ignoresSafeArea()
    }
}

/// An arc band: centre line radius r, width w, from angle a0 (left, larger)
/// to a1, angles counterclockwise from +x (y up), drawn in view coordinates.
struct Band: Shape {
    var c: CGPoint, r: Double, w: Double, a0: Double, a1: Double

    func path(in rect: CGRect) -> Path {
        var path = Path()
        guard a0 - a1 > 0.05 else { return path }
        let steps = max(2, Int((a0 - a1) / 1.5) + 2)
        func pt(_ a: Double, _ rr: Double) -> CGPoint {
            let x = a * .pi / 180
            return CGPoint(x: c.x + rr * cos(x), y: c.y - rr * sin(x))
        }
        for k in 0...steps {
            let a = a0 - (a0 - a1) * Double(k) / Double(steps)
            k == 0 ? path.move(to: pt(a, r + w / 2)) : path.addLine(to: pt(a, r + w / 2))
        }
        for k in 0...steps {
            path.addLine(to: pt(a1 + (a0 - a1) * Double(k) / Double(steps), r - w / 2))
        }
        path.closeSubpath()
        return path
    }
}
