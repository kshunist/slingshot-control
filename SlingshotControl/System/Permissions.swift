import AppKit
import ApplicationServices
import IOKit.hid
import Security

/// The permissions the experiment app needs, attached to this app (not to a
/// terminal as with the Python version).
enum Permissions {
    /// Accessibility: sending the "Switch to Desktop N" shortcut.
    static var accessibility: Bool { AXIsProcessTrusted() }

    /// Shows the system dialog that adds this app to the Accessibility list.
    static func requestAccessibility() {
        // the value of kAXTrustedCheckOptionPrompt (the global is not
        // concurrency-safe in Swift 6)
        _ = AXIsProcessTrustedWithOptions(
            ["AXTrustedCheckOptionPrompt": true] as CFDictionary)
    }

    /// Input Monitoring: global key and mouse monitors (Esc, clicks).
    static var inputMonitoring: Bool {
        IOHIDCheckAccess(kIOHIDRequestTypeListenEvent) == kIOHIDAccessTypeGranted
    }

    static func requestInputMonitoring() {
        _ = IOHIDRequestAccess(kIOHIDRequestTypeListenEvent)
    }

    static func openSettings(_ pane: String) {
        let url = "x-apple.systempreferences:com.apple.preference.security?\(pane)"
        if let url = URL(string: url) { NSWorkspace.shared.open(url) }
    }

    /// How this build is signed: the team id, or "ad-hoc" (Sign to Run
    /// Locally: permissions may need granting again after a rebuild).
    static var signing: String {
        var code: SecCode?
        var staticCode: SecStaticCode?
        var info: CFDictionary?
        guard SecCodeCopySelf([], &code) == errSecSuccess, let code,
              SecCodeCopyStaticCode(code, [], &staticCode) == errSecSuccess,
              let staticCode,
              SecCodeCopySigningInformation(
                  staticCode, SecCSFlags(rawValue: kSecCSSigningInformation),
                  &info) == errSecSuccess,
              let dict = info as? [String: Any]
        else { return "unknown" }
        if let team = dict[kSecCodeInfoTeamIdentifier as String] as? String {
            return "team \(team)"
        }
        return "ad-hoc (Sign to Run Locally)"
    }
}
