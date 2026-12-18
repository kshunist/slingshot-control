import AppKit

/// Going where a release points (A6, 2026-12-02, after hand test 2):
/// **first the space, then the window.**
///
/// - same space: bring the window front (WindowFocus) at once
/// - a desktop: Ctrl+N; a window on it is brought front once macOS reports
///   the arrival (Accessibility sees a space's windows only while it is on
///   screen - asking for it from a full-screen app did nothing)
/// - a full-screen app: the window server is asked to bring its window
///   front (WindowFocus; worked for Dia and Claude) and AX makes the app
///   frontmost; if the space has not changed 0.4 s later (Notion, ChatGPT:
///   the call returned 0 and nothing moved) the Mac is stepped there with
///   "Move left / right a space" (Ctrl+arrow), which always works
/// - nothing arrives within 2 s: dropped, logged
@MainActor
final class Navigator {
    let switcher: Switcher
    private struct Job {
        let id: Int, target: UInt64, then: (() -> Void)?, t0: Double
        var method: String
    }
    private var job: Job?
    private var jobs = 0
    private var observer: NSObjectProtocol?
    var log: (String) -> Void = { print($0) }
    /// the Mac reached the picked space (method, ms after the release), or
    /// did not (ms nil): for the usage log
    var onArrive: ((String, Double?) -> Void)?

    static let stepAfter = 0.4, giveUp = 2.0

    init(switcher: Switcher) {
        self.switcher = switcher
        observer = NSWorkspace.shared.notificationCenter.addObserver(
            forName: NSWorkspace.activeSpaceDidChangeNotification, object: nil,
            queue: .main) { [weak self] _ in
            MainActor.assumeIsolated { self?.arrived() }
        }
    }

    /// Go to item i of m (its window w, or the space itself).
    func go(_ m: SpaceModel, item i: Int, window w: Int?) {
        guard i < m.items.count else { return }
        let it = m.items[i]
        let win = w.flatMap { $0 < it.windows.count ? it.windows[$0] : nil }
        let front: (() -> Void)? = win.map { win in
            { [weak self] in self?.log("\(it.label) · \(win.app): "
                                       + WindowFocus.focus(pid: win.pid, wid: win.id)) }
        }
        if it.space == m.current {  // here already: the window only
            front?()
            return
        }
        jobs += 1
        let id = jobs
        job = Job(id: id, target: it.space, then: front, t0: now(),
                  method: it.isDesktop ? "ctrlN" : "server")
        switch it.kind {
        case .desktop(let n):
            switcher.go(desktop: n)
        case .fullScreen:
            if let app = it.windows.first {
                log("\(it.label): " + WindowFocus.focus(pid: app.pid, wid: app.id)
                    + (WindowFocus.frontmost(pid: app.pid) ? " · AX frontmost" : ""))
            }
            Task { [weak self] in
                try? await Task.sleep(for: .seconds(Self.stepAfter))
                guard let self, let j = job, j.id == id else { return }
                job?.method = "steps"
                step(from: m, to: i)
            }
        }
        Task { [weak self] in
            try? await Task.sleep(for: .seconds(Self.giveUp))
            guard let self, let j = job, j.id == id else { return }
            job = nil
            log("did not arrive at \(it.label) within \(Self.giveUp) s")
            onArrive?(j.method, nil)
        }
    }

    /// Step the Mac from where it is now to item i with Ctrl+arrow.
    private func step(from m: SpaceModel, to i: Int) {
        let now = SpaceModel.read()
        guard let here = now.currentIndex, i < now.items.count else { return }
        let n = i - here
        guard n != 0 else { return }
        let key = n > 0 ? Keys.moveRight : Keys.moveLeft
        log("stepping \(abs(n)) space(s) \(n > 0 ? "right" : "left") to \(now.items[i].label)")
        for _ in 0..<abs(n) { Keys.press(key) }
    }

    private func arrived() {
        guard let j = job, SpaceModel.activeSpace == j.target else { return }
        job = nil
        onArrive?(j.method, (now() - j.t0) * 1000)
        j.then?()
    }
}

extension Keys {
    /// Both "Move left / right a space" shortcuts are on.
    static var spaceArrowsOn: Bool {
        let domain = "com.apple.symbolichotkeys" as CFString
        CFPreferencesAppSynchronize(domain)
        guard let all = CFPreferencesCopyAppValue("AppleSymbolicHotKeys" as CFString, domain)
                as? [String: Any] else { return true }  // never changed: on by default
        return ["79", "81"].allSatisfy { id in
            guard let e = all[id] as? [String: Any] else { return true }
            return (e["enabled"] as? NSNumber)?.boolValue ?? true
        }
    }

    /// "Move left / right a space" (symbolic hotkeys 79 / 81), as set in
    /// System Settings; Ctrl+arrow if they cannot be read.
    static var moveLeft: Shortcut { spaceArrow(79, fallback: 123) }
    static var moveRight: Shortcut { spaceArrow(81, fallback: 124) }

    private static func spaceArrow(_ id: Int, fallback code: CGKeyCode) -> Shortcut {
        let domain = "com.apple.symbolichotkeys" as CFString
        if let all = CFPreferencesCopyAppValue("AppleSymbolicHotKeys" as CFString, domain)
               as? [String: Any],
           let entry = all["\(id)"] as? [String: Any],
           let value = entry["value"] as? [String: Any],
           let params = value["parameters"] as? [NSNumber], params.count == 3 {
            return Shortcut(keyCode: CGKeyCode(params[1].intValue), modifiers: params[2].uint64Value)
        }
        return Shortcut(keyCode: code, modifiers: 0x840000)  // Ctrl + function (arrow) key
    }
}
