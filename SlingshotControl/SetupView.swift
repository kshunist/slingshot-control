import AppKit
import Observation
import SwiftUI

/// What the setup window shows, refreshed on the main actor.
@MainActor
@Observable
final class SetupModel {
    var accessibility = false
    var inputMonitoring = false
    var signing = ""
    var devices: Int?
    var trackpadError: String?
    var frames = 0
    var touching = 0
    var maxTouching = 0
    var panelShown = false
    var paramsError: String?
    var gestures: [(name: String, on: Bool)] = []
    var displays: [String] = []
    var hud: ArcHUDController?
    var usageURL: URL?
    var openStyle = OpenStyle.saved {
        didSet { hud?.setStyle(openStyle) }
    }
    /// the settings window's tab (2026-12-06: setup check and settings in one
    /// window); Setup first when something needs the user at launch
    var tab: SettingsTab = SetupModel.needsAttentionAtLaunch ? .setup : .general
    var spaceArrows = true
    var rearrange = false

    // The user's steps on the Setup tab, in order (2026-12-06, first-run test)
    var stepAccessibility: Bool { accessibility }
    var stepGestures: Bool { !gestures.contains(where: \.on) }
    var stepDesktopKeys: Bool {
        guard let s = switcher else { return false }
        return s.desktops >= 1 && s.missingShortcuts.isEmpty
    }
    var stepSpaceArrows: Bool { spaceArrows }
    var stepRearrange: Bool { !rearrange }
    var stepsLeft: Int {
        [stepAccessibility, stepGestures, stepDesktopKeys, stepSpaceArrows, stepRearrange]
            .filter { !$0 }.count
    }
    /// something on the Setup tab needs the user (its tab shows a warning)
    var needsAttention: Bool { stepsLeft > 0 }
    /// F10: show a picture of the aimed space (needs Screen Recording)
    var previewsOn = UserDefaults.standard.object(forKey: "previews") as? Bool ?? true {
        didSet {
            UserDefaults.standard.set(previewsOn, forKey: "previews")
            hud?.previews.enabled = previewsOn
            if previewsOn && !PreviewStore.allowed { PreviewStore.requestAccess() }
        }
    }

    /// Open the setup window at launch: a permission or a 4-finger system
    /// gesture is in the way (else the app starts in the menu bar only).
    static var needsAttentionAtLaunch: Bool {
        !Permissions.accessibility || SystemSettings.fourFingerGestures().contains(where: \.on)
            || !Keys.spaceArrowsOn || Keys.desktopShortcuts().isEmpty || SystemSettings.spacesRearrange
    }

    /// One line for the menu bar menu.
    var menuStatus: String {
        guard let hud else { return "Starting…" }
        let n = hud.space.items.count
        return hudOn ? "\(n) spaces · last: \(hud.lastEvent)" : "Off"
    }
    var switcher: Switcher?
    var hudOn = true {
        didSet { hud?.enabled = hudOn }
    }

    private var panel: OverlayPanel?

    func start() {
        signing = Permissions.signing
        if let url = Bundle.main.executableURL,
           let built = try? url.resourceValues(forKeys: [.contentModificationDateKey])
               .contentModificationDate {
            signing += " · built " + built.formatted(date: .omitted, time: .standard)
        }
        do {
            devices = try Trackpad.start()
        } catch {
            trackpadError = "\(error)"
        }
        Task { await refreshLoop() }
    }

    private func refreshLoop() async {
        var tick = 0
        while true {
            let (fingers, count) = touchStore.snapshot()
            frames = count
            touching = fingers.filter(\.isDown).count
            maxTouching = max(maxTouching, touching)
            if tick % 30 == 0 {  // permissions about once a second
                accessibility = Permissions.accessibility
                inputMonitoring = Permissions.inputMonitoring
                gestures = SystemSettings.fourFingerGestures()
                spaceArrows = Keys.spaceArrowsOn
                rearrange = SystemSettings.spacesRearrange
                if tick % 60 == 0, let s = switcher {
                    s.refresh()  // desktops, shortcuts: every 2 s
                }
                displays = NSScreen.screens.map { s in
                    "\(s.localizedName) \(Int(s.frame.width))×\(Int(s.frame.height))"
                }
            }
            tick += 1
            try? await Task.sleep(for: .milliseconds(33))
        }
    }

    /// The overlay panel for 3 s: switch desktops meanwhile, it should stay.
    func showPanel() {
        guard panel == nil, let screen = NSScreen.underPointer else { return }
        let p = OverlayPanel(screen: screen) { TestPill() }
        p.orderFrontRegardless()
        panel = p
        panelShown = true
        Task {
            try? await Task.sleep(for: .seconds(3))
            p.orderOut(nil)
            panel = nil
            panelShown = false
        }
    }
}

/// The Setup tab of the settings window (2026-12-06, first-run test: "too
/// busy; split what I must do from what is automatic, in order"): first the
/// user's steps, numbered, each with its own button; then what the app checks
/// by itself; diagnostics folded away. Input Monitoring is gone: nothing
/// needs it (the click tap runs on Accessibility).
struct SetupView: View {
    let model: SetupModel

    var body: some View {
        Form {
            Section {
                step(1, "Allow Accessibility", done: model.stepAccessibility,
                     how: "Lets Slingshot switch desktops, bring windows forward and catch the click while aiming.") {
                    Button("Allow…") { Permissions.requestAccessibility() }
                    Button("Open Settings") { Permissions.openSettings("Privacy_Accessibility") }
                }
                step(2, "Turn off four-finger trackpad gestures", done: model.stepGestures,
                     how: model.stepGestures ? "Four fingers belong to Slingshot."
                         : "Trackpad › More Gestures: set \(gesturesOn) to three fingers or off.") {
                    Button("Open Trackpad") { open("com.apple.Trackpad-Settings.extension") }
                }
                step(3, "Turn on “Switch to Desktop” shortcuts", done: model.stepDesktopKeys,
                     how: "Keyboard › Keyboard Shortcuts › Mission Control: tick Switch to Desktop 1, 2, … "
                         + "(make the desktops first)." + missingText) {
                    Button("Open Keyboard") { open("com.apple.Keyboard-Settings.extension") }
                }
                step(4, "Turn on “Move left / right a space”", done: model.stepSpaceArrows,
                     how: "Same list: Ctrl+← / →. Used when a full-screen app does not come to the front.") {
                    Button("Open Keyboard") { open("com.apple.Keyboard-Settings.extension") }
                }
                step(5, "Turn off “Automatically rearrange Spaces”", done: model.stepRearrange,
                     how: "Desktop & Dock › Mission Control. Otherwise the spaces change order and an aim points elsewhere.") {
                    Button("Open Desktop & Dock") { open("com.apple.Desktop-Settings.extension") }
                }
            } header: {
                HStack {
                    Text("Your steps")
                    Spacer()
                    Text(model.stepsLeft == 0 ? "All done ✓" : "\(model.stepsLeft) left")
                        .foregroundStyle(model.stepsLeft == 0 ? .green : .orange)
                }
            } footer: {
                Text("Each line turns ✓ by itself within a second. If Accessibility stays off after allowing it, quit and reopen the app.")
                    .font(.caption).foregroundStyle(.secondary)
            }
            Section("Checked automatically") {
                check("Trackpad", ok: model.frames > 0, trackpadText)
                check("Display", ok: model.displays.count == 1, displayText)
                check("Spaces", ok: (model.switcher?.desktops ?? 0) >= 1, desktopText)
                check("Slingshot", ok: model.hud != nil && model.hudOn, hudText)
            }
            Section {
                DisclosureGroup("Diagnostics") {
                    check("Signing", ok: model.signing.hasPrefix("team"), model.signing)
                    check("Last switch", ok: true, model.switcher?.lastSwitch ?? "–")
                    check("Last gesture", ok: true, model.hud?.lastEvent ?? "–")
                    HStack {
                        Button(model.panelShown ? "Panel shown…" : "Show test panel (3 s)") {
                            model.showPanel()
                        }
                        .disabled(model.panelShown)
                        Text("Covers the screen without taking focus; switch desktops meanwhile, it should stay.")
                            .font(.caption).foregroundStyle(.secondary)
                    }
                    if let error = model.paramsError {
                        Text(error).foregroundStyle(.red)
                    }
                }
            }
        }
        .formStyle(.grouped)
    }

    private func open(_ pane: String) {
        if let url = URL(string: "x-apple.systempreferences:" + pane) { NSWorkspace.shared.open(url) }
    }

    private var gesturesOn: String {
        model.gestures.filter(\.on).map(\.name).joined(separator: ", ")
    }

    private var missingText: String {
        guard let s = model.switcher, !s.missingShortcuts.isEmpty else { return "" }
        return " Missing: Desktop " + s.missingShortcuts.map(String.init).joined(separator: ", ") + "."
    }

    private var desktopText: String {
        guard let s = model.switcher else { return "–" }
        return "\(s.desktops) desktops · \(s.fullScreen) full-screen app(s), read again at every pull"
    }

    private var displayText: String {
        model.displays.count > 1
            ? "\(model.displays.count) displays: the arc follows the pointer; one display works best"
            : (model.displays.first ?? "–")
    }

    private var hudText: String {
        guard model.hud != nil else { return "not running" }
        return model.hudOn ? "on · pull with four fingers" : "off (General tab)"
    }

    /// fixed width: the counts change while you touch, the line must not move
    private var trackpadText: String {
        if let error = model.trackpadError { return error }
        guard model.frames > 0 else {
            return "no touches yet - touch the trackpad (if it stays ✗: allow Input Monitoring in Privacy & Security)"
        }
        return "\(model.touching) finger(s) now · up to \(model.maxTouching)"
    }

    private func step<Buttons: View>(_ n: Int, _ title: String, done: Bool, how: String,
                                     @ViewBuilder buttons: () -> Buttons) -> some View {
        HStack(alignment: .top, spacing: 12) {
            ZStack {
                Circle().fill(done ? Color.green : Color.secondary.opacity(0.25))
                if done {
                    Image(systemName: "checkmark").font(.caption.bold()).foregroundStyle(.white)
                } else {
                    Text("\(n)").font(.callout.bold())
                }
            }
            .frame(width: 24, height: 24)
            VStack(alignment: .leading, spacing: 3) {
                Text(title).font(.body.weight(.semibold))
                    .foregroundStyle(done ? .secondary : .primary)
                Text(how).font(.callout).foregroundStyle(.secondary)
                    .fixedSize(horizontal: false, vertical: true)
            }
            Spacer(minLength: 8)
            if !done {
                VStack(alignment: .trailing, spacing: 4) { buttons() }
                    .controlSize(.small)
            }
        }
        .padding(.vertical, 2)
    }

    private func check(_ name: String, ok: Bool, _ detail: String) -> some View {
        HStack(spacing: 10) {
            Image(systemName: ok ? "checkmark.circle.fill" : "exclamationmark.circle.fill")
                .foregroundStyle(ok ? .green : .orange)
            Text(name).frame(width: 90, alignment: .leading)
            Text(detail)
                .foregroundStyle(.secondary)
                .monospacedDigit()
                .lineLimit(1)
                .truncationMode(.tail)
            Spacer(minLength: 0)
        }
    }
}
