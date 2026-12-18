import Foundation

/// System settings the app reads (never writes).
enum SystemSettings {
    private static let trackpad = "com.apple.AppleMultitouchTrackpad"

    private static func value(_ key: String, _ domain: String) -> Any? {
        CFPreferencesCopyAppValue(key as CFString, domain as CFString)
    }

    /// The 4-finger system gestures and whether each is on (a missing setting
    /// is the macOS default, on). Re-read every call.
    static func fourFingerGestures() -> [(name: String, on: Bool)] {
        CFPreferencesAppSynchronize(trackpad as CFString)
        return [("swipe ←→", "TrackpadFourFingerHorizSwipeGesture"),
                ("swipe ↑↓", "TrackpadFourFingerVertSwipeGesture"),
                ("pinch", "TrackpadFourFingerPinchGesture")].map { name, key in
            (name, (value(key, trackpad) as? Int) != 0)
        }
    }

    /// Desktop & Dock › Mission Control › "Automatically rearrange Spaces
    /// based on most recent use" (Dock's mru-spaces; missing = the macOS
    /// default, on). On, the spaces change order and an aim points elsewhere.
    static var spacesRearrange: Bool {
        CFPreferencesAppSynchronize("com.apple.dock" as CFString)
        return (value("mru-spaces", "com.apple.dock") as? Bool) ?? true
    }
}
