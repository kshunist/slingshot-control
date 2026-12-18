import AppKit
import SwiftUI

/// The live v3.1 HUD (A5, 2026-12-02): reads the touches on a main-thread
/// timer (~120 Hz) and feeds an ArcHUD, shown in an overlay panel over every
/// space. **The menu follows the Mac**: whenever four fingers land, the
/// spaces and their windows are read again (SpaceModel, about 1.5 ms), so
/// the arc has as many segments as there are desktops and full-screen apps
/// now, and each desktop as many window slices as it has windows.
///
/// Aiming uses the fingers that started the gesture (a fifth finger or the
/// thumb does not move the aim); lifting one of them releases. A trackpad
/// click while aiming opens the desktop's windows (v3.1, OPEN_MODE click)
/// and is swallowed (ClickTap), so the app under the pointer never gets it.
@MainActor
final class ArcHUDController {
    static let fingers = 4          // fingers that start a pull
    static let holdLimit = 10.0     // s; a pull held longer is dropped

    let p: Params
    let hud: ArcHUD
    private(set) var space: SpaceModel
    private let icons = IconCache()
    private var panel: OverlayPanel
    private var panelStale: String?        // wake / display change: make a new panel at the next show
    private var panelChecked = false       // this pull's panel is known to be on the space
    private var systemObservers: [NSObjectProtocol] = []
    private let view: ArcHUDView
    private var screenSize: CGSize = .zero
    private var geometry: ArcGeometry
    private var timer: Timer?
    private var aimIDs: Set<Int32> = []    // fingers that aim this gesture
    private(set) var style = OpenStyle.saved
    private var liftPending: Double?       // lift: one aiming finger went up then
    private var liftDone = false           // lift: used in this gesture
    private var shift = Point(x: 0, y: 0)  // keeps the aim still when the aiming fingers change
    private var lastAim: Point?
    private var landPending: Double?       // lift: a finger put back, since then
    private var lockedAim: Point?          // lift: three fingers on a desktop with nothing to open
    private var blocked = false            // dropped pull: wait until fingers lift
    private var shown = false
    private var clickTap: ClickTap?
    private var haptics = Haptics()
    private var launchObserver: NSObjectProtocol?
    /// pictures of the spaces (F10), taken now and then, never during a pull
    let previews = PreviewStore()

    var enabled = true                     // off: touches are ignored
    var usage: UsageLog?                   // the anonymous use record
    /// a release picked item i of `space` (window index or nil = the space)
    var onPick: ((SpaceModel, Int, Int?) -> Void)?
    private(set) var lastEvent = "–"
    var clickTapOK: Bool { clickTap?.ok ?? false }

    init(_ p: Params, screen: NSScreen) {
        self.p = p
        space = SpaceModel.read()
        let items = HUDItem.from(space, icons: icons)
        hud = ArcHUD(p, items: items)
        panel = OverlayPanel(screen: screen) { EmptyView() }
        geometry = ArcGeometry(p, screen: screen.frame.size)
        view = ArcHUDView(frame: .zero, flat: false)
        panel.contentView = view
        place(screen)
        apply(style)
        hud.onSelect = { [unowned self] s, _, dur, info in picked(s, dur, info) }
        // icons of apps that start later, made before the next pull
        launchObserver = NSWorkspace.shared.notificationCenter.addObserver(
            forName: NSWorkspace.didLaunchApplicationNotification, object: nil,
            queue: .main) { [weak self] note in
            let app = note.userInfo?[NSWorkspace.applicationUserInfoKey] as? NSRunningApplication
            MainActor.assumeIsolated {
                if let app { self?.warm(app) }
            }
        }
        hud.onCancel = { [unowned self] pull, dur, info in
            lastEvent = String(format: "cancel · pull %.3f · %.2f s", hypot(pull.x, pull.y), dur)
            print(lastEvent)
            usage?.cancel(items: space.items.count, duration: dur, info: info)
        }
    }

    func start() {
        if PreviewStore.featureOn {  // off for now (2026-12-06, plan 6.18)
            previews.enabled = UserDefaults.standard.object(forKey: "previews") as? Bool ?? true
            previews.paused = { [unowned self] in hud.logic.active || shown }
            previews.start()
        }
        clickTap = ClickTap(
            active: { [unowned self] in hud.logic.active },
            press: { [unowned self] in
                // nothing aimed (the centre, layer 0): the overview, in every style
                if hud.logic.layer != 2 && hud.logic.selection == nil {
                    toggleOverview()
                    return
                }
                guard style == .click else { return }  // other styles: swallowed only
                hud.press()
                haptics.clicked(now())
            })
        if !(clickTap?.ok ?? false) {
            print("click tap unavailable (Accessibility permission?): clicks will not open windows")
        }
        let timer = Timer(timeInterval: 0.008, repeats: true) { [weak self] _ in
            MainActor.assumeIsolated { self?.tick() }
        }
        RunLoop.main.add(timer, forMode: .common)
        self.timer = timer
        watchSystem()
    }

    /// The HUD on this screen (another display, a new resolution). The
    /// panel covers the HUD's box only, not the screen (window server load).
    private func place(_ screen: NSScreen) {
        let size = screen.frame.size
        let k = AppSettings.shared.hudScale
        let box = ArcGeometry.box(p, screen: size, scale: k)
        panel.cover(screen, box: box)
        guard size != screenSize || k != geometry.k else { return }
        screenSize = size
        view.frame = NSRect(origin: .zero, size: box.size)
        geometry = ArcGeometry(p, screen: size, origin: box.origin, scale: k)
    }

    /// How the windows open (menu bar); takes effect from the next pull.
    func setStyle(_ s: OpenStyle) {
        style = s
        UserDefaults.standard.set(s.rawValue, forKey: OpenStyle.key)
        if !hud.logic.active { apply(s) }
    }

    private func apply(_ s: OpenStyle) {
        hud.logic.setOpening(s.logicMode, openPull: s == .band ? OpenStyle.bandOpen : p.openPull)
        hud.logic.holdWindows = s == .lift            // F9: three fingers stay on the windows
        hud.logic.cancelReturn = OpenStyle.cancelReturn  // F11: come back halfway = cancel
        hud.logic.focusByWindows = true  // aimed: wider the more windows it holds
        hud.band = s == .band ? (OpenStyle.bandStart, OpenStyle.bandOpen, OpenStyle.bandGive) : nil
        hud.reduceMotion = NSWorkspace.shared.accessibilityDisplayShouldReduceMotion
        usage?.style = s.rawValue
    }

    /// Read the spaces and windows now and make them the menu (at every
    /// pull; logged when slow, since the HUD waits for it).
    func refresh() {
        let t0 = now()
        space = SpaceModel.read()
        hud.setItems(HUDItem.from(space, icons: icons,
                                  previews: PreviewStore.featureOn
                                      ? previews.previews(for: space, icons: icons) : [:]))
        hud.current = space.currentIndex
        let ms = (now() - t0) * 1000
        if ms > 4 { print(String(format: "menu read took %.1f ms", ms)) }
    }

    /// The overview (2026-12-09): every desktop's window arc at once
    /// (ArcHUD.overviewArcs); a second click hides it.
    private func toggleOverview() {
        let t = now()
        guard !hud.overview else {
            hud.showOverview(false, now: t)
            return
        }
        hud.showOverview(true, now: t)
        haptics.clicked(t)
        usage?.overview(items: space.items.count)
        lastEvent = "overview · \(space.items.count) spaces"
        print(lastEvent)
    }

    /// An app's icon made ahead (converting it at a pull held the HUD back).
    private func warm(_ app: NSRunningApplication) {
        _ = icons.icon(pid: app.processIdentifier)
    }

    private func tick() {
        let t = now()
        let touches = touchStore.snapshot().fingers.filter(\.isDown)
        if !enabled {
            if hud.logic.active { hud.logic.reset() }
        } else if blocked {
            blocked = touches.count >= Self.fingers
        } else if !hud.logic.active && touches.count >= Self.fingers {
            // a new pull: the menu as the Mac is now, on the screen in use
            refresh()
            if let screen = NSScreen.underPointer { place(screen) }
            apply(style)
            hud.stretchMax = AppSettings.shared.stretch   // Settings, from this pull
            gainFrom = nil
            aimIDs = Set(touches.prefix(Self.fingers).map(\.id))
            liftPending = nil
            liftDone = false
            landPending = nil
            lockedAim = nil
            shift = Point(x: 0, y: 0)
            lastAim = nil
            feed(touches, t)
        } else if hud.logic.active {
            feed(touches, t)
            if let t0 = hud.logic.tStart, t - t0 > Self.holdLimit {
                hud.logic.reset()
                blocked = true
                lastEvent = "dropped: held longer than \(Int(Self.holdLimit)) s"
            }
        }
        if AppSettings.shared.haptics {
            haptics.follow(hud.logic, now: t, quiet: p, openTick: style != .click)
        }
        let show = hud.visible(t)
        if show { view.render(hud.frame(t, geometry)) }
        if show != shown {
            if show { showPanel() } else { panel.orderOut(nil) }
            shown = show
        } else if show && !panelChecked {
            checkPanel()  // the first frames after a space change
        }
    }

    // MARK: the panel over full-screen apps (bug 2026-12-06)

    /// Bug (user, 2026-12-06): after the app had run a while, the HUD still
    /// showed on desktops but not over full-screen apps (the haptics were
    /// felt, so the gesture ran). The panel had stopped joining full-screen
    /// spaces. Now: its level and space behaviour are set again at every
    /// show, and when it still is not on the space in front, a new panel
    /// takes the view (as after wake or a display change).
    private func showPanel() {
        if let why = panelStale {
            panelStale = nil
            rebuildPanel(why)
            return
        }
        panel.reassert()
        panel.orderFrontRegardless()
        panelChecked = false
        checkPanel()
    }

    /// Is the shown panel on the space in front? Checked until it is, at
    /// most once a pull rebuilt (a space change may still be sliding).
    private func checkPanel() {
        guard shown || panel.isVisible else { return }
        if panel.isOnActiveSpace {
            panelChecked = true
            return
        }
        guard !hud.leaving else { return }  // our own switch is sliding away
        panelChecked = true
        rebuildPanel("not on the active space")
    }

    private func rebuildPanel(_ why: String) {
        let frame = panel.frame
        panel.orderOut(nil)
        let fresh = OverlayPanel(screen: NSScreen.underPointer ?? NSScreen.screens[0]) { EmptyView() }
        fresh.setFrame(frame, display: false)
        fresh.contentView = view
        panel = fresh
        fresh.orderFrontRegardless()
        let policy = NSApp.activationPolicy() == .accessory ? "accessory" : "\(NSApp.activationPolicy().rawValue)"
        print("HUD panel rebuilt (\(why)); on the active space now: \(fresh.isOnActiveSpace), "
              + "space \(space.currentIndex.map { space.items[$0].label } ?? "?"), app policy \(policy)")
    }

    /// Sleep, wake and display changes can drop a window from the
    /// full-screen spaces: use a new panel at the next show.
    private func watchSystem() {
        let watched: [(NotificationCenter, Notification.Name, String)] = [
            (NSWorkspace.shared.notificationCenter, NSWorkspace.didWakeNotification, "wake"),
            (NSWorkspace.shared.notificationCenter, NSWorkspace.screensDidWakeNotification, "screens woke"),
            (NotificationCenter.default, NSApplication.didChangeScreenParametersNotification, "display change"),
        ]
        systemObservers = watched.map { center, name, why in
            center.addObserver(forName: name, object: nil, queue: .main) { [weak self] _ in
                MainActor.assumeIsolated { self?.panelStale = why }
            }
        }
    }

    /// The aiming fingers' centroid. One of them lifted = release, except
    /// one up while the other three stay down for liftConfirm: OpenStyle.lift
    /// opens the windows and the three aim on (the aim kept still across the
    /// change); OpenStyle.band cancels. More fingers up = release.
    /// Settings › Sensitivity: the finger travel from where this pull
    /// started, times the gain, is what the logic sees.
    private var gainFrom: Point?
    private func send(_ c: Point?, _ t: Double) {
        guard let c else {
            gainFrom = nil
            hud.update(nil, now: t)
            return
        }
        let g = AppSettings.shared.sensitivity
        let o = gainFrom ?? c
        gainFrom = o
        hud.update(Point(x: o.x + (c.x - o.x) * g, y: o.y + (c.y - o.y) * g), now: t)
    }

    private func feed(_ touches: [Touch], _ t: Double) {
        let aim = touches.filter { aimIDs.contains($0.id) }
        func centre(_ f: [Touch]) -> Point {
            let n = Double(f.count)
            return Point(x: f.reduce(0) { $0 + Double($1.x) } / n + shift.x,
                         y: f.reduce(0) { $0 + Double($1.y) } / n + shift.y)
        }
        let missing = aimIDs.count - aim.count
        if missing == 0, !aim.isEmpty {
            liftPending = nil
            // F8 (lift): three fingers aiming and a fourth put back down =
            // back to the desktops (after liftConfirm, so a brush does not count)
            if style == .lift, liftDone, let extra = touches.first(where: { !aimIDs.contains($0.id) }) {
                if landPending == nil { landPending = t }
                if t - landPending! >= OpenStyle.liftConfirm, let last = lastAim {
                    landPending = nil
                    liftDone = false
                    lockedAim = nil
                    aimIDs.insert(extra.id)
                    let four = touches.filter { aimIDs.contains($0.id) }
                    shift = Point(x: 0, y: 0)
                    let raw = centre(four)
                    shift = Point(x: last.x - raw.x, y: last.y - raw.y)
                    hud.logic.closeWindows(now: t)
                    send(last, t)
                    return
                }
            } else {
                landPending = nil
            }
            let c = lockedAim ?? centre(aim)
            lastAim = lockedAim == nil ? c : lastAim
            send(c, t)
            return
        }
        if style == .band, missing == 1, aim.count >= 3, let last = lastAim {
            // rubber band: one finger up (the rest staying) = cancel
            if liftPending == nil { liftPending = t }
            if t - liftPending! < OpenStyle.liftConfirm {
                send(last, t)  // wait: a release lifts the others too
                return
            }
            liftPending = nil
            hud.cancel(now: t)
            blocked = true  // the three left down start nothing
            return
        }
        if style == .lift, !liftDone, missing == 1, aim.count >= 3, let last = lastAim {
            if liftPending == nil { liftPending = t }
            if t - liftPending! < OpenStyle.liftConfirm {
                send(last, t)  // wait: a release lifts the others too
                return
            }
            // one finger up and the rest stayed: open, and aim on with three
            liftDone = true
            liftPending = nil
            aimIDs = Set(aim.map(\.id))
            shift = Point(x: 0, y: 0)
            let raw = centre(aim)
            shift = Point(x: last.x - raw.x, y: last.y - raw.y)
            if hud.logic.layer == 1 { hud.press() }
            send(last, t)
            // F8: three fingers mean "this desktop": with no windows to open
            // the aim stays on it (release goes there, a fourth finger frees it)
            if hud.logic.layer == 1 { lockedAim = last }
            return
        }
        send(nil, t)  // released
    }

    private func picked(_ s: NodeLogic.Selection, _ dur: Double, _ info: NodeLogic.Info) {
        guard s.item < space.items.count else { return }
        let it = space.items[s.item]
        let win = s.window.map { " window \($0 + 1)" } ?? ""
        lastEvent = String(format: "select %@%@ · layer %d · %.2f s", it.label, win, info.layer, dur)
        print(lastEvent)
        usage?.pick(kind: s.window != nil ? "window" : it.isDesktop ? "desktop" : "app",
                    item: s.item, of: space.items.count, windows: it.windows.count,
                    here: it.space == space.current, duration: dur, info: info)
        if it.space != space.current {  // the Mac slides: no held menu, no capture
            hud.leave()
            previews.hold()
        }
        onPick?(space, s.item, s.window)
    }
}

/// Input that belongs to the slingshot while it is in use, kept from the
/// app under the pointer: an active CGEvent tap (needs Accessibility).
/// - clicks while a pull is held: they open the windows (press, click style)
///   and are swallowed
/// - scrolling and trackpad gestures (2026-12-03, user: "4 fingers keep
///   scrolling"): with the 3/4-finger system gestures off, macOS turns a
///   multi-finger drag into scroll events. Swallowed while 3+ fingers are
///   down or a pull is held, and the momentum scroll that follows a pull
///   (for `momentumTime`). Two-finger scrolling is never touched.
@MainActor
final class ClickTap {
    private let active: () -> Bool
    private let press: () -> Void
    private var swallowing = false
    private var port: CFMachPort?
    private var lastBusy = -1e9         // last time the slingshot had the fingers
    static let momentumTime = 2.0
    var ok: Bool { port != nil }

    // trackpad gesture events (NSEvent types): rotate 18, begin / end
    // gesture 19 / 20, gesture 29, magnify 30, swipe 31, smart magnify 32
    private static let gestureTypes: [UInt32] = [18, 19, 20, 29, 30, 31, 32]

    init(active: @escaping () -> Bool, press: @escaping () -> Void) {
        self.active = active
        self.press = press
        var mask = (1 << CGEventType.leftMouseDown.rawValue) | (1 << CGEventType.leftMouseUp.rawValue)
            | (1 << CGEventType.leftMouseDragged.rawValue) | (1 << CGEventType.scrollWheel.rawValue)
        for t in Self.gestureTypes { mask |= 1 << t }
        port = CGEvent.tapCreate(tap: .cgSessionEventTap, place: .headInsertEventTap,
                                 options: .defaultTap, eventsOfInterest: CGEventMask(mask),
                                 callback: clickTapCallback,
                                 userInfo: Unmanaged.passUnretained(self).toOpaque())
        if let port {
            let src = CFMachPortCreateRunLoopSource(nil, port, 0)
            CFRunLoopAddSource(CFRunLoopGetMain(), src, .commonModes)
            CGEvent.tapEnable(tap: port, enable: true)
        }
    }

    /// The slingshot has the fingers: a pull is held or 3+ fingers are down.
    private func busy() -> Bool {
        let b = active() || touchStore.snapshot().fingers.filter(\.isDown).count >= 3
        if b { lastBusy = now() }
        return b
    }

    /// true = swallow the event. momentum: a scroll event's momentum phase.
    func handle(_ type: CGEventType, momentum: Int64) -> Bool {
        switch type {
        case .tapDisabledByTimeout, .tapDisabledByUserInput:
            if let port { CGEvent.tapEnable(tap: port, enable: true) }
            return false
        case .leftMouseDown:
            guard active() else { return false }
            press()
            swallowing = true
            return true
        case .leftMouseUp:
            defer { swallowing = false }
            return swallowing
        case .leftMouseDragged:
            return swallowing
        case .scrollWheel:
            if busy() { return true }
            return momentum != 0 && now() - lastBusy < Self.momentumTime  // its glide
        default:  // trackpad gestures
            return busy()
        }
    }
}

private let clickTapCallback: CGEventTapCallBack = { _, type, event, refcon in
    guard let refcon else { return Unmanaged.passUnretained(event) }
    let bits = UInt(bitPattern: refcon)  // the tap runs on the main run loop
    let momentum = type == .scrollWheel
        ? event.getIntegerValueField(.scrollWheelEventMomentumPhase) : 0
    let swallow = MainActor.assumeIsolated {
        Unmanaged<ClickTap>.fromOpaque(UnsafeRawPointer(bitPattern: bits)!)
            .takeUnretainedValue().handle(type, momentum: momentum)
    }
    return swallow ? nil : Unmanaged.passUnretained(event)
}

/// Force Touch ticks (the Lab's Haptics): a light tick when the aimed space
/// or window changes; none for the same target again within HAPTIC_QUIET,
/// none within CLICK_QUIET of a trackpad click (the click is the feedback).
@MainActor
struct Haptics {
    private var last: NodeLogic.Selection?
    private var lastTick: (NodeLogic.Selection, Double)?
    private var clickAt = -1.0

    mutating func clicked(_ now: Double) { clickAt = now }

    private var lastLayer = 0

    mutating func follow(_ logic: NodeLogic, now: Double, quiet p: Params, openTick: Bool) {
        let s = logic.active ? logic.selection : nil
        defer { last = s }
        let layer = logic.active ? logic.layer : 0
        if openTick, layer == 2, lastLayer != 2 {  // the band gave / the finger lifted
            NSHapticFeedbackManager.defaultPerformer.perform(.levelChange, performanceTime: .now)
            clickAt = now  // no light tick right on top of it
        }
        lastLayer = layer
        guard let s, s != last else { return }
        if now - clickAt < p.clickQuiet { return }
        if let (t, at) = lastTick, t == s, now - at < p.hapticQuiet { return }
        NSHapticFeedbackManager.defaultPerformer.perform(.alignment, performanceTime: .now)
        lastTick = (s, now)
    }
}
