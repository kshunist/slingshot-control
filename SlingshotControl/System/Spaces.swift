import AppKit

/// Desktops (Spaces) read through private CoreGraphics calls, read only (the
/// Spaces part of 04_app/measure/macos.py).
enum Spaces {
    private typealias MainConnection = @convention(c) () -> Int32
    private typealias GetActiveSpace = @convention(c) (Int32) -> UInt64
    private typealias CopyDisplaySpaces = @convention(c) (Int32) -> Unmanaged<CFArray>?

    private struct API: @unchecked Sendable {
        let cid: Int32
        let active: GetActiveSpace
        let displays: CopyDisplaySpaces
    }

    private static let api: API? = {
        let path = "/System/Library/Frameworks/CoreGraphics.framework/CoreGraphics"
        guard let lib = dlopen(path, RTLD_NOW),
              let c = dlsym(lib, "CGSMainConnectionID"),
              let a = dlsym(lib, "CGSGetActiveSpace"),
              let d = dlsym(lib, "CGSCopyManagedDisplaySpaces")
        else { return nil }
        let main = unsafeBitCast(c, to: MainConnection.self)
        return API(cid: main(), active: unsafeBitCast(a, to: GetActiveSpace.self),
                   displays: unsafeBitCast(d, to: CopyDisplaySpaces.self))
    }()

    static var available: Bool { api != nil }

    static func activeSpace() -> UInt64 { api.map { $0.active($0.cid) } ?? 0 }

    /// Desktop space ids in Mission Control order and the number of
    /// full-screen app spaces, on the display that shows the active space.
    static func list() -> (desktops: [UInt64], fullScreen: Int) {
        guard let api, let raw = api.displays(api.cid)?.takeRetainedValue(),
              let displays = raw as? [[String: Any]]
        else { return ([], 0) }
        let now = api.active(api.cid)
        for d in displays {
            let spaces = d["Spaces"] as? [[String: Any]] ?? []
            let ids = spaces.compactMap { ($0["ManagedSpaceID"] as? NSNumber)?.uint64Value }
            if ids.contains(now) || displays.count == 1 {
                let desks = spaces.filter { ($0["type"] as? NSNumber)?.intValue ?? 0 == 0 }
                    .compactMap { ($0["ManagedSpaceID"] as? NSNumber)?.uint64Value }
                return (desks, ids.count - desks.count)
            }
        }
        return ([], 0)
    }

    /// Number (1 ...) of the desktop on screen, nil on a full-screen app.
    static func currentDesktop() -> Int? {
        let desks = list().desktops, sid = activeSpace()
        return desks.firstIndex(of: sid).map { $0 + 1 }
    }
}
