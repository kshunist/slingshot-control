import AppKit

/// The menu's items read from macOS (plan A3): the spaces of the display in
/// use, left to right in Mission Control order (desktops and full-screen app
/// spaces), and each desktop's windows. Read only; no permission needed
/// (window titles would need Screen Recording - app names are enough).
///
/// Spaces: private CGSCopyManagedDisplaySpaces (as Spaces.swift). Windows:
/// public CGWindowListCopyWindowInfo + private CGSCopySpacesForWindows - the
/// same calls as 04_app/measure/window_switch_test.py, tried on this Mac
/// 2026-11-29. Windows keep their creation order (window number), so a
/// window keeps its slice while it lives.
struct SpaceModel: Sendable {
    struct Window: Sendable, Equatable {
        let id: CGWindowID
        let pid: pid_t
        let app: String
        var bounds: CGRect = .zero   // global display coordinates, y down (CGWindow)
    }

    struct Item: Sendable, Equatable {
        enum Kind: Sendable, Equatable {
            case desktop(Int)      // its number on this display (Ctrl+N)
            case fullScreen        // an app (or two, split view) in full screen
        }
        let space: UInt64
        let kind: Kind
        let windows: [Window]      // oldest first; for a full-screen space its app(s)

        var isDesktop: Bool { if case .desktop = kind { true } else { false } }

        /// Apps of a full-screen space (split view: two, left to right), else [].
        var apps: [Window] {
            guard !isDesktop else { return [] }
            var seen = Set<pid_t>()   // split view: left app first
            return windows.sorted { $0.bounds.minX < $1.bounds.minX }
                .filter { seen.insert($0.pid).inserted }
        }

        var label: String {
            switch kind {
            case .desktop(let n): "Desktop \(n)"
            case .fullScreen: apps.map(\.app).joined(separator: " | ").ifEmpty("Full screen")
            }
        }
    }

    static let maxItems = 10      // more than this: the first 10 (segments < 10 degrees)
    static let minSize = 100.0    // px; smaller layer-0 windows are panels
    static let skipOwners: Set<String> = [
        "Window Server", "Dock", "Control Center", "SystemUIServer",
        "Notification Center", "WindowManager"]

    let items: [Item]
    let current: UInt64           // the space on screen
    let dropped: Int              // spaces past maxItems
    let unplaced: Int             // windows on no space (minimized, hidden) or on all

    /// Window counts for NodeLogic.setItems: a desktop's windows (0 = empty),
    /// a full-screen space 1 (no window arc).
    var windowCounts: [Int] { items.map { $0.isDesktop ? $0.windows.count : 1 } }

    /// Index of the item on screen, nil if none of ours.
    var currentIndex: Int? { items.firstIndex { $0.space == current } }

    // MARK: reading

    private typealias MainConnection = @convention(c) () -> Int32
    private typealias GetActiveSpace = @convention(c) (Int32) -> UInt64
    private typealias CopyDisplaySpaces = @convention(c) (Int32) -> Unmanaged<CFArray>?
    private typealias CopySpacesForWindows =
        @convention(c) (Int32, Int32, CFArray) -> Unmanaged<CFArray>?
    private typealias WindowIsOrderedIn =
        @convention(c) (Int32, UInt32, UnsafeMutablePointer<Bool>) -> Int32

    private struct API: @unchecked Sendable {
        let cid: Int32
        let active: GetActiveSpace
        let displays: CopyDisplaySpaces
        let spacesFor: CopySpacesForWindows
        let orderedIn: WindowIsOrderedIn?   // SkyLight; nil = treat all as shown
    }

    private static let api: API? = {
        let path = "/System/Library/Frameworks/CoreGraphics.framework/CoreGraphics"
        guard let lib = dlopen(path, RTLD_NOW),
              let c = dlsym(lib, "CGSMainConnectionID"),
              let a = dlsym(lib, "CGSGetActiveSpace"),
              let d = dlsym(lib, "CGSCopyManagedDisplaySpaces"),
              let w = dlsym(lib, "CGSCopySpacesForWindows")
        else { return nil }
        let main = unsafeBitCast(c, to: MainConnection.self)
        let sky = dlopen("/System/Library/PrivateFrameworks/SkyLight.framework/SkyLight", RTLD_NOW)
        let o = sky.flatMap { dlsym($0, "SLSWindowIsOrderedIn") }
        return API(cid: main(), active: unsafeBitCast(a, to: GetActiveSpace.self),
                   displays: unsafeBitCast(d, to: CopyDisplaySpaces.self),
                   spacesFor: unsafeBitCast(w, to: CopySpacesForWindows.self),
                   orderedIn: o.map { unsafeBitCast($0, to: WindowIsOrderedIn.self) })
    }()

    static var available: Bool { api != nil }

    /// The space on screen now (cheap: no window list).
    static var activeSpace: UInt64 { api.map { $0.active($0.cid) } ?? 0 }

    /// Spaces (all kinds) of the display that shows the active space.
    private static func spaces(_ api: API) -> (ids: [UInt64], desktop: [Bool]) {
        guard let raw = api.displays(api.cid)?.takeRetainedValue(),
              let displays = raw as? [[String: Any]] else { return ([], []) }
        let now = api.active(api.cid)
        for d in displays {
            let spaces = d["Spaces"] as? [[String: Any]] ?? []
            let ids = spaces.compactMap { ($0["ManagedSpaceID"] as? NSNumber)?.uint64Value }
            if ids.contains(now) || displays.count == 1 {
                let desk = spaces.map { (($0["type"] as? NSNumber)?.intValue ?? 0) == 0 }
                return (ids, desk)
            }
        }
        return ([], [])
    }

    private static func spacesOf(_ api: API, _ wid: CGWindowID) -> [UInt64] {
        let arr = [NSNumber(value: wid)] as CFArray
        guard let out = api.spacesFor(api.cid, 7, arr)?.takeRetainedValue() as? [NSNumber]
        else { return [] }
        return out.map(\.uint64Value)
    }

    /// Whether the window is shown on its space (ordered in). A window an app
    /// hid but kept (2026-12-07: Typora keeps closed document windows) still
    /// belongs to its desktop but is not on screen there: not a window to pick.
    /// True for windows on other spaces that are shown there.
    private static func isShown(_ api: API, _ wid: CGWindowID) -> Bool {
        guard let f = api.orderedIn else { return true }
        var on = false
        return f(api.cid, wid, &on) != 0 || on
    }

    /// Read the spaces and their windows now.
    static func read() -> SpaceModel {
        guard let api else { return SpaceModel(items: [], current: 0, dropped: 0, unplaced: 0) }
        let (ids, desktop) = spaces(api)
        let me = getpid()
        let info = CGWindowListCopyWindowInfo([.optionAll, .excludeDesktopElements],
                                              kCGNullWindowID) as? [[String: Any]] ?? []
        var bySpace: [UInt64: [Window]] = [:]
        var unplaced = 0
        for w in info {
            let app = w[kCGWindowOwnerName as String] as? String ?? "?"
            let pid = (w[kCGWindowOwnerPID as String] as? NSNumber)?.int32Value ?? 0
            let layer = (w[kCGWindowLayer as String] as? NSNumber)?.intValue ?? 1
            let b = w[kCGWindowBounds as String] as? [String: Any] ?? [:]
            let width = (b["Width"] as? NSNumber)?.doubleValue ?? 0
            let height = (b["Height"] as? NSNumber)?.doubleValue ?? 0
            let bx = (b["X"] as? NSNumber)?.doubleValue ?? 0
            let by = (b["Y"] as? NSNumber)?.doubleValue ?? 0
            guard layer == 0, width >= minSize, height >= minSize, pid != me,
                  !skipOwners.contains(app),
                  let wid = (w[kCGWindowNumber as String] as? NSNumber)?.uint32Value
            else { continue }
            let on = spacesOf(api, wid)
            guard on.count == 1, ids.contains(on[0]), isShown(api, wid) else {
                unplaced += 1
                continue
            }
            bySpace[on[0], default: []].append(Window(id: wid, pid: pid, app: app,
                                                      bounds: CGRect(x: bx, y: by, width: width,
                                                                     height: height)))
        }
        var items: [Item] = []
        var n = 0
        for (k, sid) in ids.enumerated() {
            let wins = (bySpace[sid] ?? []).sorted { $0.id < $1.id }
            if desktop[k] {
                n += 1
                items.append(Item(space: sid, kind: .desktop(n), windows: wins))
            } else {
                items.append(Item(space: sid, kind: .fullScreen, windows: wins))
            }
        }
        let dropped = max(0, items.count - maxItems)
        return SpaceModel(items: Array(items.prefix(maxItems)), current: api.active(api.cid),
                          dropped: dropped, unplaced: unplaced)
    }

    /// `--list-spaces`: what the menu would show now.
    func describe() -> String {
        var lines = ["Spaces on this display (left -> right), menu items \(items.count):"]
        for (i, it) in items.enumerated() {
            let here = it.space == current ? "  <- now" : ""
            let opens = it.isDesktop && it.windows.count >= 2 ? "  (opens \(it.windows.count) windows)" : ""
            lines.append(String(format: "  %2d  space %5llu  %@%@%@", i + 1, it.space,
                                it.label, opens, here))
            if it.isDesktop {
                for (k, w) in it.windows.enumerated() {
                    lines.append("          window \(k + 1): \(w.app)  (id \(w.id), pid \(w.pid))")
                }
            }
        }
        if dropped > 0 { lines.append("  \(dropped) more spaces not in the menu (max \(Self.maxItems))") }
        lines.append("  windows not listed (minimized, hidden, on all desktops): \(unplaced)")
        lines.append("  NodeLogic windows: \(windowCounts)")
        return lines.joined(separator: "\n")
    }
}

private extension String {
    func ifEmpty(_ other: String) -> String { isEmpty ? other : self }
}
