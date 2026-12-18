import AppKit
import Observation

/// Sends "Switch to Desktop N" and reports the arrival from NSWorkspace's
/// space-change notification (M3 of slingshot_hud.py).
@MainActor
@Observable
final class Switcher {
    static let arriveTimeout = 1.5  // s; no space change by then = failed

    private(set) var layout: Layout
    private(set) var shortcuts: [Int: Keys.Shortcut] = [:]
    private(set) var desktops = 0
    private(set) var fullScreen = 0
    private(set) var current: Int?          // target index (or home) on screen
    private(set) var lastSwitch = "–"
    var enabled = true                       // off: the HUD only shows the choice

    /// target (or home) now on screen, ms since the switch was sent (nil if
    /// the app did not send one)
    @ObservationIgnored var onArrive: ((Int?, Double?) -> Void)?
    @ObservationIgnored private var pending: (to: Int, t0: Double, id: Int)?
    @ObservationIgnored private var sent = 0
    @ObservationIgnored private var observer: NSObjectProtocol?

    init(targets n: Int) {
        layout = .plain(n)
        refresh(targets: n)
        observer = NSWorkspace.shared.notificationCenter.addObserver(
            forName: NSWorkspace.activeSpaceDidChangeNotification, object: nil,
            queue: .main) { [weak self] _ in
            MainActor.assumeIsolated { self?.spaceChanged() }
        }
    }

    /// Re-read desktops and shortcuts (after the user changes them).
    func refresh(targets n: Int) {
        let list = Spaces.list()
        desktops = list.desktops.count
        fullScreen = list.fullScreen
        layout = .detect(targets: n, desktops: desktops)
        shortcuts = Keys.desktopShortcuts()
        current = layout.target(at: Spaces.currentDesktop())
    }

    /// macOS desktops without a shortcut, of those the layout uses.
    var missingShortcuts: [Int] {
        (1...layout.row.count).filter { shortcuts[$0] == nil }
    }

    var canSwitch: Bool {
        Permissions.accessibility && !shortcuts.isEmpty && desktops >= layout.row.count
    }

    /// Re-read with as many targets as there are desktops now (v3.1: the
    /// menu follows the Mac, no fixed layout).
    func refresh() { refresh(targets: max(1, Spaces.list().desktops.count)) }

    /// v3.1: go to macOS Desktop n (its Ctrl+N shortcut).
    func go(desktop n: Int) {
        guard enabled else { return }
        guard let key = shortcuts[n] else {
            lastSwitch = "no shortcut for macOS Desktop \(n)"
            print(lastSwitch)
            return
        }
        if Keys.secureInput { print("secure keyboard entry is on: the shortcut may be blocked") }
        pending = (to: n - 1, t0: now(), id: sent + 1)
        sent += 1
        Keys.press(key)
    }

    /// v3.1: a full-screen app's space - activating the app goes there.
    func go(app pid: pid_t, name: String) {
        guard enabled, let app = NSRunningApplication(processIdentifier: pid) else { return }
        app.activate()
        lastSwitch = "activate \(name)"
        print(lastSwitch)
    }

    /// Go to target i (or home).
    func go(to i: Int) {
        guard enabled, let n = layout.desktop(of: i) else { return }
        guard let key = shortcuts[n] else {
            lastSwitch = "no shortcut for macOS Desktop \(n)"
            print(lastSwitch)
            return
        }
        if Keys.secureInput {
            print("secure keyboard entry is on: the shortcut may be blocked")
        }
        sent += 1
        let id = sent
        pending = (to: i, t0: now(), id: id)
        Keys.press(key)
        Task { [weak self] in
            try? await Task.sleep(for: .seconds(Self.arriveTimeout))
            guard let self, let p = pending, p.id == id else { return }
            pending = nil
            lastSwitch = "no switch within \(Self.arriveTimeout) s (\(layout.label(p.to)))"
            print(lastSwitch)
        }
    }

    private func spaceChanged() {
        current = layout.target(at: Spaces.currentDesktop())
        let p = pending
        pending = nil
        var ms: Double?
        if let p {
            ms = (now() - p.t0) * 1000
            lastSwitch = String(format: "arrived %@  %.0f ms after release", layout.label(current), ms!)
                + (current == p.to ? "" : "  (wanted \(layout.label(p.to)))")
        } else {
            lastSwitch = "space changed -> \(layout.label(current))"
        }
        print(lastSwitch)
        onArrive?(current, ms)
    }
}
