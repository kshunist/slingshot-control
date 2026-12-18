import AppKit
import ApplicationServices

/// Bring one window to the front, on whatever space it is (A6, 2026-12-02):
/// a full-screen app's window, or a window on this or another desktop.
///
/// Why not NSRunningApplication.activate(): since macOS 14 activation is
/// cooperative - a request from an app that is not active is honoured only
/// if the active app lets it. The HUD app never is active, so from one
/// full-screen app to another nothing happened (user, 2026-12-02; from
/// Desktop 1 it worked while our own setup window there was active).
///
/// How: the window server's own calls, as window switchers do (AltTab):
/// SkyLight _SLPSSetFrontProcessWithOptions(psn, window id, user generated)
/// makes the app frontmost with that window, and two SLPSPostEventRecordTo
/// records make the window key; macOS switches to its space. Then
/// Accessibility AXRaise on the same window (found by _AXUIElementGetWindow)
/// lifts it above the app's other windows. Navigator calls this once the
/// Mac is on the window's space, since AX sees the windows of the current
/// space only (tried 2026-11-29, 04_app/measure/window_switch_test.py). All private: checked
/// with `available`; if missing, falls back to activate().
@MainActor
enum WindowFocus {
    // a ProcessSerialNumber (two UInt32) is passed as a raw 8-byte buffer
    private typealias GetPSN = @convention(c) (pid_t, UnsafeMutableRawPointer) -> Int32
    private typealias SetFront = @convention(c) (UnsafeMutableRawPointer, UInt32, UInt32) -> Int32
    private typealias PostRecord = @convention(c) (UnsafeMutableRawPointer, UnsafeMutablePointer<UInt8>) -> Int32
    private typealias AXGetWindow = @convention(c) (AXUIElement, UnsafeMutablePointer<UInt32>) -> Int32

    private struct API: @unchecked Sendable {
        let getPSN: GetPSN
        let setFront: SetFront
        let post: PostRecord
        let axWindow: AXGetWindow?
    }

    private static let api: API? = {
        let sky = dlopen("/System/Library/PrivateFrameworks/SkyLight.framework/SkyLight", RTLD_NOW)
        let appServices = dlopen("/System/Library/Frameworks/ApplicationServices.framework/"
                                 + "ApplicationServices", RTLD_NOW)
        guard let sky, let appServices,
              let g = dlsym(appServices, "GetProcessForPID"),
              let f = dlsym(sky, "_SLPSSetFrontProcessWithOptions"),
              let p = dlsym(sky, "SLPSPostEventRecordTo")
        else { return nil }
        return API(getPSN: unsafeBitCast(g, to: GetPSN.self),
                   setFront: unsafeBitCast(f, to: SetFront.self),
                   post: unsafeBitCast(p, to: PostRecord.self),
                   axWindow: dlsym(appServices, "_AXUIElementGetWindow")
                       .map { unsafeBitCast($0, to: AXGetWindow.self) })
    }()

    static var available: Bool { api != nil }

    /// Front: window `wid` of app `pid`. Returns what it did, for the log.
    @discardableResult
    static func focus(pid: pid_t, wid: CGWindowID) -> String {
        guard let api else {
            NSRunningApplication(processIdentifier: pid)?.activate()
            return "activate (SkyLight calls missing)"
        }
        let psn = UnsafeMutableRawPointer.allocate(byteCount: 8, alignment: 4)
        psn.initializeMemory(as: UInt8.self, repeating: 0, count: 8)
        defer { psn.deallocate() }
        guard api.getPSN(pid, psn) == 0 else {
            NSRunningApplication(processIdentifier: pid)?.activate()
            return "activate (no process number)"
        }
        let userGenerated: UInt32 = 0x200
        let err = api.setFront(psn, wid, userGenerated)
        makeKey(api, psn, wid)
        let raised = raise(pid: pid, wid: wid)
        if !raised {  // AX may not list it yet: once more, a little later
            Task { @MainActor in
                try? await Task.sleep(for: .seconds(0.25))
                raise(pid: pid, wid: wid)
            }
        }
        // (until 2026-12-02 it was raised again at 0.3 and 0.6 s every time:
        // the window could pop forward a second time after the slide)
        return "front window \(wid) (set front \(err), AX raise now \(raised))"
    }

    /// The window server's "make key window" records (as AltTab sends them).
    private static func makeKey(_ api: API, _ psn: UnsafeMutableRawPointer, _ wid: CGWindowID) {
        var bytes = [UInt8](repeating: 0, count: 0xf8)
        bytes[0x04] = 0xf8
        bytes[0x3a] = 0x10
        withUnsafeBytes(of: wid.littleEndian) { w in
            for k in 0..<4 { bytes[0x3c + k] = w[k] }
        }
        for k in 0..<0x10 { bytes[0x20 + k] = 0xff }
        bytes[0x08] = 0x01
        _ = bytes.withUnsafeMutableBufferPointer { api.post(psn, $0.baseAddress!) }
        bytes[0x08] = 0x02
        _ = bytes.withUnsafeMutableBufferPointer { api.post(psn, $0.baseAddress!) }
    }

    /// Accessibility: make the app frontmost (not bound by cooperative
    /// activation). true if AX took it.
    @discardableResult
    static func frontmost(pid: pid_t) -> Bool {
        AXUIElementSetAttributeValue(AXUIElementCreateApplication(pid),
                                     kAXFrontmostAttribute as CFString, kCFBooleanTrue) == .success
    }

    /// AXRaise the app's window with this id, if Accessibility can see it.
    @discardableResult
    static func raise(pid: pid_t, wid: CGWindowID) -> Bool {
        guard let getWindow = api?.axWindow else { return false }
        let app = AXUIElementCreateApplication(pid)
        var value: CFTypeRef?
        guard AXUIElementCopyAttributeValue(app, kAXWindowsAttribute as CFString, &value) == .success,
              let windows = value as? [AXUIElement] else { return false }
        for w in windows {
            var id: UInt32 = 0
            if getWindow(w, &id) == 0, id == wid {
                AXUIElementPerformAction(w, kAXRaiseAction as CFString)
                AXUIElementSetAttributeValue(w, kAXMainAttribute as CFString, kCFBooleanTrue)
                return true
            }
        }
        return false
    }
}
