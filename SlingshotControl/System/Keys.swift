import AppKit
import Carbon

/// The "Switch to Desktop N" shortcuts and sending them (the shortcut part of
/// 04_app/measure/macos.py).
enum Keys {
    struct Shortcut: Sendable, Equatable {
        let keyCode: CGKeyCode
        let modifiers: UInt64   // NSEvent / CGEvent modifier mask bits

        var name: String {
            let mods: [(UInt64, String)] = [(1 << 18, "Ctrl"), (1 << 19, "Opt"),
                                            (1 << 17, "Shift"), (1 << 20, "Cmd")]
            let names: [CGKeyCode: String] = [18: "1", 19: "2", 20: "3", 21: "4", 23: "5",
                                              22: "6", 26: "7", 28: "8", 25: "9", 29: "0"]
            return (mods.filter { modifiers & $0.0 != 0 }.map(\.1)
                    + [names[keyCode] ?? "key\(keyCode)"]).joined(separator: "+")
        }
    }

    static let maxDesktop = 16   // macOS has these shortcuts up to Desktop 16
    private static let hotkeyBase = 117  // symbolic hotkey id = 117 + N

    /// {desktop n: shortcut} for the enabled shortcuts (read fresh).
    static func desktopShortcuts() -> [Int: Shortcut] {
        let domain = "com.apple.symbolichotkeys" as CFString
        CFPreferencesAppSynchronize(domain)
        guard let all = CFPreferencesCopyAppValue("AppleSymbolicHotKeys" as CFString, domain)
                as? [String: Any] else { return [:] }
        var found: [Int: Shortcut] = [:]
        for n in 1...maxDesktop {
            guard let entry = all["\(hotkeyBase + n)"] as? [String: Any],
                  (entry["enabled"] as? NSNumber)?.boolValue == true,
                  let value = entry["value"] as? [String: Any],
                  let params = value["parameters"] as? [NSNumber], params.count == 3
            else { continue }
            found[n] = Shortcut(keyCode: CGKeyCode(params[1].intValue),
                                modifiers: params[2].uint64Value)
        }
        return found
    }

    /// One key press (needs Accessibility permission).
    static func press(_ s: Shortcut) {
        for down in [true, false] {
            guard let e = CGEvent(keyboardEventSource: nil, virtualKey: s.keyCode, keyDown: down)
            else { continue }
            e.flags = CGEventFlags(rawValue: s.modifiers)
            e.post(tap: .cghidEventTap)
        }
    }

    /// Some app has secure keyboard entry on (it blocks sent keys).
    static var secureInput: Bool { IsSecureEventInputEnabled() }
}
