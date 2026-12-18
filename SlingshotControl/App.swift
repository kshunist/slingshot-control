import SwiftUI

/// Slingshot Control: the slingshot HUD over every desktop and the switch on
/// release. The window is the setup check (permissions, gestures, shortcuts).
///
/// v3.1 (2026-12-02, ../app-v31-plan.md): the hierarchical arc HUD
/// (ArcHUDController). Its segments are the spaces open now - desktops and
/// full-screen apps, read again at every pull - and a click while aiming
/// opens a desktop's windows. Release (Navigator): first the space - a
/// desktop by Ctrl+N, a full-screen app by the window server, Ctrl+arrow if
/// that did not move - then, once there, the window (WindowFocus). The v1
/// HUD and experiment mode are in archive/v1-experiment.
///
/// Checks without hands: --render-hud DIR (the v3.1 HUD as PNGs), --switch-test N (open the app
/// through `open … --args` so its own permissions apply), --list-spaces
/// (the menu's spaces and windows now), --glass-test [S] (Liquid Glass HUD
/// spike, plan section 7).
@main
struct SlingshotControlApp: App {
    @NSApplicationDelegateAdaptor(AppDelegate.self) private var delegate

    var body: some Scene {
        // a menu bar app (no Dock icon). One window, three tabs (2026-12-06):
        // General, Appearance, Setup (the setup check, A7); it opens by itself,
        // on Setup, only when something needs the user
        Window("Slingshot Control", id: "settings") {
            SettingsView(model: delegate.model)
        }
        .windowResizability(.contentSize)
        .defaultLaunchBehavior(SetupModel.needsAttentionAtLaunch ? .presented : .suppressed)
        // the brand glyph (00_design/brand/logo, 2026-12-06): A "Echo", one ball
        // (user, over B "MenuBarIconFan" = three strokes)
        MenuBarExtra("Slingshot Control", image: "MenuBarIcon") {
            MenuContent(model: delegate.model)
        }
    }
}

/// The menu bar menu.
struct MenuContent: View {
    @Bindable var model: SetupModel
    @Environment(\.openWindow) private var openWindow

    private func open(_ tab: SettingsTab) {
        model.tab = tab
        openWindow(id: "settings")
        NSApp.activate()
    }

    var body: some View {
        Text(model.menuStatus)
        Toggle("Slingshot on", isOn: $model.hudOn)
        Picker("Open windows by", selection: $model.openStyle) {
            ForEach(OpenStyle.allCases) { Text($0.title).tag($0) }
        }
        if PreviewStore.featureOn {
            Toggle("Space previews", isOn: $model.previewsOn)
            if model.previewsOn && !PreviewStore.allowed {
                Button("Allow Screen Recording for previews…") { PreviewStore.requestAccess() }
            }
        }
        Divider()
        Button("Settings…") { open(.general) }
            .keyboardShortcut(",")
        Button(model.needsAttention ? "Setup check… ⚠︎" : "Setup check…") { open(.setup) }
        Button("Show usage log") {
            if let url = model.usageURL { NSWorkspace.shared.activateFileViewerSelecting([url]) }
        }
        .disabled(model.usageURL == nil)
        Divider()
        Button("Quit Slingshot Control") { NSApp.terminate(nil) }
            .keyboardShortcut("q")
    }
}

@MainActor
final class AppDelegate: NSObject, NSApplicationDelegate {
    let model = SetupModel()
    private var hud: ArcHUDController?
    private var switcher: Switcher?
    private var navigator: Navigator?

    private func arg(_ name: String) -> String? {
        let args = CommandLine.arguments
        guard let k = args.firstIndex(of: name), k + 1 < args.count else { return nil }
        return args[k + 1]
    }

    func applicationDidFinishLaunching(_ notification: Notification) {
        setvbuf(stdout, nil, _IOLBF, 0)  // log lines reach a file at once
        if CommandLine.arguments.contains("--list-spaces") {
            print(SpaceModel.read().describe())
            var ms: [Double] = []
            for _ in 0..<30 {  // how long one read takes (it runs at every gesture start)
                let t = now()
                _ = SpaceModel.read()
                ms.append((now() - t) * 1000)
            }
            ms.sort()
            print(String(format: "  read time (30 reads): median %.1f ms, max %.1f ms",
                         ms[15], ms[29]))
            exit(0)
        }
        if let dir = arg("--preview-sketch") {  // the sketch previews of this Mac's spaces
            let m = SpaceModel.read()
            let all = PreviewStore().previews(for: m, icons: IconCache())
            for (k, it) in m.items.enumerated() {
                guard let img = all[it.space] else { continue }
                let url = URL(fileURLWithPath: dir).appendingPathComponent("\(k + 1)_\(it.label).png")
                try? NSBitmapImageRep(cgImage: img).representation(using: .png, properties: [:])?
                    .write(to: url)
            }
            print("wrote \(all.count) sketches to \(dir)")
            exit(0)
        }
        if let dir = arg("--render-hud") {  // the v3.1 HUD, offscreen PNGs
            do { try ArcRender.run(dir: dir) } catch { print("render hud: \(error)") }
            exit(0)
        }
        if CommandLine.arguments.contains("--glass-compare") {
            do {
                try GlassCompare.run(seconds: Double(arg("--glass-compare") ?? "") ?? 60)
            } catch {
                print("glass compare: \(error)")
                exit(1)
            }
            return
        }
        if CommandLine.arguments.contains("--glass-test") {
            do {
                try GlassTest.run(seconds: Double(arg("--glass-test") ?? "") ?? 20)
            } catch {
                print("glass test: \(error)")
                exit(1)
            }
            return
        }
        let p: Params
        do {
            p = try Params.bundled()
        } catch {
            fail("params.json: \(error)")
            return
        }
        let switcher = Switcher(targets: max(1, Spaces.list().desktops.count))
        self.switcher = switcher
        if CommandLine.arguments.contains("--switch-test") {
            Task {
                await SwitchTest.run(switcher, targets: switcher.desktops,
                                     reps: Int(arg("--switch-test") ?? "") ?? 1)
                exit(0)
            }
            return
        }
        model.start()
        model.switcher = switcher
        guard let screen = NSScreen.underPointer else { return }
        let hud = ArcHUDController(p, screen: screen)
        // first the space (Ctrl+N / window server / Ctrl+arrow), then the window
        let navigator = Navigator(switcher: switcher)
        self.navigator = navigator
        hud.onPick = { space, item, window in navigator.go(space, item: item, window: window) }
        let usage = UsageLog(version: p.version)
        hud.usage = usage
        usage.style = hud.style.rawValue
        navigator.onArrive = { method, ms in usage.arrive(method: method, ms: ms) }
        model.usageURL = usage.url
        model.hud = hud
        self.hud = hud
        hud.start()
        print("Slingshot Control v3.1 (\(p.version)): \(hud.space.items.count) spaces in the menu")
    }

    /// Opening the app again while it runs (Spotlight, Finder, Launchpad)
    /// opens the settings window (2026-12-07): the way in when the menu bar
    /// icon is hidden (behind the notch, or not allowed in System Settings ›
    /// Menu Bar). The SwiftUI window if it exists, else an AppKit one.
    private var reopenWindow: NSWindow?

    func applicationShouldHandleReopen(_ sender: NSApplication, hasVisibleWindows flag: Bool) -> Bool {
        let w = NSApp.windows.first { $0.identifier?.rawValue.hasPrefix("settings") == true }
            ?? reopenWindow ?? {
                let w = NSWindow(contentViewController: NSHostingController(rootView: SettingsView(model: model)))
                w.title = "Slingshot Control"
                w.styleMask = [.titled, .closable, .miniaturizable]
                w.isReleasedWhenClosed = false
                w.center()
                reopenWindow = w
                return w
            }()
        if model.needsAttention { model.tab = .setup }
        w.makeKeyAndOrderFront(nil)
        NSApp.activate()
        return false
    }

    private func fail(_ message: String) {
        model.paramsError = message
        model.start()
        let alert = NSAlert()
        alert.messageText = "Slingshot Control cannot start"
        alert.informativeText = message
        alert.runModal()
    }
}
