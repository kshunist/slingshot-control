import AppKit
import SwiftUI

/// Borderless panel above everything, on every desktop and over full-screen
/// apps, that never takes focus or clicks (overlay_panel in slingshot_hud.py).
final class OverlayPanel: NSPanel {
    init<Content: View>(screen: NSScreen, level: NSWindow.Level = .screenSaver,
                        @ViewBuilder content: () -> Content) {
        super.init(contentRect: screen.frame,
                   styleMask: [.borderless, .nonactivatingPanel],
                   backing: .buffered, defer: false)
        self.level = level
        collectionBehavior = Self.behavior
        isOpaque = false
        backgroundColor = .clear
        hasShadow = false
        ignoresMouseEvents = true
        hidesOnDeactivate = false
        contentView = NSHostingView(rootView: content())
    }

    override var canBecomeKey: Bool { false }
    override var canBecomeMain: Bool { false }

    /// On every desktop and over every full-screen app.
    static let behavior: NSWindow.CollectionBehavior = [.canJoinAllSpaces, .stationary,
                                                        .fullScreenAuxiliary, .ignoresCycle]

    /// Set the level and space behaviour again before showing (2026-12-06:
    /// after a while the HUD stopped showing over full-screen apps only).
    func reassert(level wanted: NSWindow.Level = .screenSaver) {
        if level != wanted { level = wanted }
        if collectionBehavior != Self.behavior { collectionBehavior = Self.behavior }
    }

    /// Cover this screen (another display, or a changed resolution).
    func cover(_ screen: NSScreen) {
        if frame != screen.frame { setFrame(screen.frame, display: true) }
    }

    /// Cover only this part of the screen, given y down from the screen's
    /// top (the HUD's box: the window server then composites a small window,
    /// not the whole screen at 120 Hz).
    func cover(_ screen: NSScreen, box: CGRect) {
        let f = screen.frame
        let r = NSRect(x: f.minX + box.minX, y: f.maxY - box.maxY, width: box.width, height: box.height)
        if frame != r { setFrame(r, display: true) }
    }
}

extension NSScreen {
    /// The display the pointer is on (where the user is working), else the
    /// main one.
    static var underPointer: NSScreen? {
        let p = NSEvent.mouseLocation
        return screens.first { NSMouseInRect(p, $0.frame, false) } ?? main ?? screens.first
    }
}

/// S0 test content: a pill in the middle of the screen.
struct TestPill: View {
    var body: some View {
        Text("Slingshot panel test")
            .font(.system(size: 17, weight: .bold))
            .foregroundStyle(Color(white: 0.07))
            .padding(.horizontal, 28)
            .padding(.vertical, 14)
            .background(Capsule().fill(Color(white: 0.96)))
            .frame(maxWidth: .infinity, maxHeight: .infinity)
            .background(Color.black.opacity(0.35))
    }
}
