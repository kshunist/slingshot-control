import AppKit

/// The v3.1 HUD's state between NodeLogic and the view: what the Lab's
/// draw_arc_menu / draw_slingshot / draw_anims work out each frame (eased
/// segments, the drawn aim, squeezed dots, window slices, the release
/// animations), as plain shapes to draw (`HUDFrame`). Judging stays in
/// NodeLogic; this only draws it.
@MainActor
final class ArcHUD {
    let p: Params
    let logic: NodeLogic
    private(set) var items: [HUDItem] = []
    var current: Int?                         // the item on screen

    /// after the logic's own callbacks (switching, logging: A5-A6)
    var onSelect: ((NodeLogic.Selection, Point, Double, NodeLogic.Info) -> Void)?
    var onCancel: ((Point, Double, NodeLogic.Info) -> Void)?

    private var drawn: [(a0: Double, a1: Double)] = []   // eased segments
    private var arcT: Double?
    private var arcOff = 0.0                             // eased aim offset
    private var shot: (t0: Double, pull: Point, sel: NodeLogic.Selection,
                       spans: [NodeLogic.Span], left: Double?)?
    private var snap: (t0: Double, pull: Point)?
    private var lastNow = 0.0
    private var wasActive = false
    /// the pick goes to another space: the HUD fades at once instead of
    /// holding (2026-12-02, smoothness: the panel is pinned to every space,
    /// so a menu held over the sliding screen looked stuck)
    private(set) var leaving = false
    static let leaveFade = 0.12

    /// Fade the release animation out now (the Mac is about to slide).
    func leave() { leaving = true }

    /// OpenStyle.band: the drawn pull resists past `start` (a rubber band).
    var band: (start: Double, open: Double, give: Double)?

    // MARK: the overview (2026-12-09, user: Mission Control is also for looking)
    /// A click with nothing aimed opens every desktop's window arc at once,
    /// side by side on the window ring (each group as near its desktop as
    /// the others leave room for; slices narrower than a real window arc
    /// when there are many), as Mission Control shows every space's windows
    /// without going anywhere. View only: judging is unchanged; aiming at a
    /// desktop brings its windows forward and dims the others, a click on
    /// it (click style) opens its real window arc. Ends with the gesture or
    /// another click with nothing aimed. (A first try drew sketches of each
    /// space; the user wanted the windows themselves, 2026-12-09.)
    private(set) var overview = false
    private var overviewT = 0.0
    /// degrees between desktops' groups (wide) and between the windows of
    /// one group (narrow): which windows belong together has to read at once
    nonisolated static let overviewGroupGap = 8.0, overviewSliceGap = 0.8
    /// the ring may reach this far past the desktop arc's ends (degrees)
    nonisolated static let overviewReach = 10.0
    /// share of the ring the windows may fill: the rest is slack that lets
    /// each group sit by its desktop instead of being packed end to end
    nonisolated static let overviewFill = 0.8

    func showOverview(_ on: Bool, now: Double) {
        overview = on
        overviewT = now
    }

    // MARK: macOS design pass (2026-12-06, plan 6.17)
    /// System Settings › Accessibility › Display › Reduce motion: no springs,
    /// no grow-in (the arc just fades)
    var reduceMotion = false
    /// Aim, then pull (2026-12-06, user: "growing outward the moment it is
    /// aimed blurs the two"): aiming widens a segment sideways only (the
    /// layout's ARC_FOCUS) - no lift, no extra thickness. Pulling on past the
    /// dead zone grows the aimed segment outward (its inner edge stays),
    /// less and less like a web page pulled past its end (overscroll()), up
    /// to overMax pt; it follows the hand closely and springs back with a
    /// small bounce when let go. Drawing only; every open style.
    private var over: [Double] = [], overV: [Double] = []
    nonisolated static let overMax = 30.0, overC = 0.55
    /// the user's stretch (Settings; 0 = off), pt at HUD size 1
    var stretchMax = ArcHUD.overMax
    private var pullPx = 1600.0   // pt per pad width (ArcGeometry.S), from the last frame
    nonisolated static func overscroll(_ x: Double, max d: Double) -> Double {
        x <= 0 ? 0 : (1 - 1 / (x * overC / d + 1)) * d
    }
    /// the window arc grows out of its desktop on a spring (it was a 0.12 s ease)
    static let openResponse = 0.24, openDamping = 0.72
    /// a pull starts: the arc grows in from this much of its radius, fading in
    static let appearFrom = 0.86, appearResponse = 0.30, appearFade = 0.09

    static let shotTime = 0.3, snapTime = 0.4, fadeTime = 0.15, openTime = 0.12
    /// The aim's rubber band (2026-12-06, R1 "my fingers travel too far";
    /// the haptic detent was removed the same day - mixed up with the aim tick):
    /// the hand and the aim dot run out with the pull up to aimKnee × aimFull,
    /// then give less and less (aimSoft: 0.85 at aimFull, 0.96 at 1.5 ×) - the
    /// aim dot reaches the arc's inner edge right at aimFull; past the knee the
    /// aimed segment overscrolls (over). aimFull = the Lab's AIM_REACH
    /// (0.11; 0.085 buzzed too early, user 12/6). Drawing only: what is aimed
    /// is judged as before (direction; the dead zone is 0.05).
    nonisolated static let aimFull = 0.11, aimKnee = 0.6
    nonisolated static func aimSoft(_ x: Double) -> Double {
        guard x > aimKnee else { return max(0, x) }
        let rest = 1 - aimKnee
        return aimKnee + rest * (1 - exp(-(x - aimKnee) / rest))
    }
    /// app icons larger than the number tiles (R2, F10: "the icons are too
    /// small"), pt: a full-screen app's on the desktop arc, a window's
    /// window dots: this far outside the band's outer rim, pt (2026-12-07)
    static let dotOut = 6.0
    static let appIcon = 38.0, appIconOn = 46.0, winIcon = 34.0, winIconOn = 42.0
    /// F10 (R2): the aimed space's preview outside the arc, fading in with
    /// the pull "like light shining on it": faint at the dead zone, full at
    /// previewFull (pad widths). Layer 1 only (the window arc takes its place)
    nonisolated static let previewFull = 0.14, previewGap = 22.0
    nonisolated static func previewWidth(_ screen: CGSize) -> Double { min(340, screen.width * 0.2) }

    init(_ p: Params, items: [HUDItem]) {
        self.p = p
        logic = NodeLogic(p, windows: items.map(\.windowCount))
        self.items = items
        logic.onSelect = { [unowned self] s, pull, dur, info in
            shot = (lastNow, pull, s, info.spans, info.layer == 2 ? info.arcLeft : nil)
            snap = nil
            onSelect?(s, pull, dur, info)
        }
        logic.onCancel = { [unowned self] pull, dur, info in
            snap = (lastNow, pull)
            shot = nil
            onCancel?(pull, dur, info)
        }
    }

    /// New items (not during a gesture).
    func setItems(_ items: [HUDItem]) {
        guard !logic.active else { return }
        self.items = items
        logic.setItems(items.map(\.windowCount))
        drawn = []
    }

    func update(_ centroid: Point?, now: Double) {
        lastNow = now
        logic.update(centroid, now: now)
        if logic.active && !wasActive {  // a new pull
            leaving = false
            overview = false
        }
        wasActive = logic.active
        step(now)
    }

    private var hold: Double { leaving ? 0 : max(Self.shotTime, p.hudTime) }
    private var fade: Double { leaving ? Self.leaveFade : Self.fadeTime }

    func press() { logic.press() }

    /// Cancel the pull now (snaps back as a cancel does).
    func cancel(now: Double) {
        lastNow = now
        logic.cancel(now: now)
        wasActive = false
        step(now)
    }

    /// Something to show: a gesture, or its release animation.
    func visible(_ now: Double) -> Bool {
        if logic.active { return true }
        if let s = shot, now < s.t0 + hold + fade { return true }
        if let s = snap, now < s.t0 + Self.snapTime { return true }
        return false
    }

    // MARK: layout over time

    /// (layout, window arc's left end) to show: the gesture's, or the one a
    /// pick was made in while its animation runs; v3.1 never past the ends.
    private func target(_ now: Double) -> ([NodeLogic.Span], Double?) {
        var out: ([NodeLogic.Span], Double?)
        if logic.active {
            out = (logic.layout(), logic.layer == 2 ? logic.arcLeft : nil)
        } else if let s = shot {
            out = (s.spans, s.left)
        } else {
            out = (logic.arcLayout(), nil)
        }
        if p.layoutReach != nil {
            let hi = 90 + p.arcSpan / 2 + logic.arcEdge, lo = 90 - p.arcSpan / 2 - logic.arcEdge
            out.0 = out.0.map { NodeLogic.Span(item: $0.item, left: min(hi, $0.left),
                                               right: max(lo, $0.right)) }
        }
        return out
    }

    /// Ease the drawn segments (focusTime) and the drawn aim offset (aimGlide).
    private func step(_ now: Double) {
        let (spans, _) = target(now)
        let dt = arcT.map { min(0.1, now - $0) } ?? 0
        arcT = now
        let k = dt > 0 ? 1 - exp(-dt / p.focusTime) : 1
        var goal = Array(repeating: (a0: 90.0, a1: 90.0), count: items.count)
        for s in spans where s.item < goal.count { goal[s.item] = (s.left, s.right) }
        if drawn.count != goal.count {
            drawn = goal
        } else {
            for i in drawn.indices {
                drawn[i] = (drawn[i].a0 + (goal[i].a0 - drawn[i].a0) * k,
                            drawn[i].a1 + (goal[i].a1 - drawn[i].a1) * k)
            }
        }
        let g = logic.active ? logic.offset : 0.0
        let kg = dt > 0 ? 1 - exp(-dt / p.aimGlide) : 1
        arcOff += (g - arcOff) * kg
        let n = max(1, Int(ceil(dt / 0.004))), h = dt / Double(n)
        // overscroll of the aimed segment (layer 1)
        if over.count != items.count {
            over = Array(repeating: 0, count: items.count)
            overV = over
        }
        var push = 0.0
        if logic.active, logic.layer == 1 {
            let len = hypot(logic.pull.x, logic.pull.y)
            let x = (len - p.deadZone) * pullPx
            push = Self.overscroll(x, max: stretchMax)
        }
        let ow = 2 * .pi / (logic.active ? 0.10 : 0.30)
        let oz = logic.active ? 1.0 : 0.55
        for d in over.indices {
            let goal = logic.active && d == logic.selection?.item ? push : 0
            if reduceMotion || dt == 0 {
                over[d] = goal
                overV[d] = 0
                continue
            }
            for _ in 0..<n {
                overV[d] += (-ow * ow * (over[d] - goal) - 2 * oz * ow * overV[d]) * h
                over[d] += overV[d] * h
            }
        }
    }

    /// A damped spring from 0 to 1 after t s (overshoots a little).
    nonisolated static func spring(_ t: Double, response: Double, damping z: Double) -> Double {
        guard t > 0 else { return 0 }
        let w = 2 * .pi / response, wd = w * (1 - z * z).squareRoot()
        return 1 - exp(-z * w * t) * (cos(wd * t) + z * w / wd * sin(wd * t))
    }

    private var segs: [(a0: Double, a1: Double)] {
        drawn.count == items.count ? drawn
            : logic.arcLayout().map { ($0.left, $0.right) }
    }

    /// Window slices of item d: e = 0 inside its segment, 1 on the window arc.
    private func slices(_ d: Int, e: Double, spans: [(a0: Double, a1: Double)],
                        left: Double?) -> [(Double, Double)] {
        let (a0, a1) = spans[d]
        let n = logic.count(d)
        let left = left ?? (a0 + a1) / 2 + Double(n) * p.sliceAngle / 2
        return (0..<n).map { k in
            let p0 = a0 + (a1 - a0) * Double(k) / Double(n)
            let p1 = a0 + (a1 - a0) * Double(k + 1) / Double(n)
            let b0 = left - p.sliceAngle * Double(k), b1 = b0 - p.sliceAngle
            return (p0 + (b0 - p0) * e, p1 + (b1 - p1) * e)
        }
    }

    /// Segments squeezed to nothing: a dot each, lined up outward from the
    /// last visible segment's end (the Lab's squeezed_dots).
    private func squeezed(_ spans: [(a0: Double, a1: Double)], r0: Double) -> [Int: Double] {
        let dot = 4.0, clear = 7.0
        let shown = spans.indices.filter {
            (spans[$0].a0 - p.arcGap / 2) - (spans[$0].a1 + p.arcGap / 2) >= 1.5
        }
        guard let i0 = shown.first, let i1 = shown.last, shown.count < spans.count else { return [:] }
        let deg = { (px: Double) in px / max(r0, 1) * 180 / .pi }
        let first = deg(dot + clear), stepA = deg(2 * dot + clear)
        var out: [Int: Double] = [:]
        let left = spans[i0].a0 - p.arcGap / 2
        for (j, i) in stride(from: i0 - 1, through: 0, by: -1).enumerated() {
            out[i] = left + first + Double(j) * stepA
        }
        let right = spans[i1].a1 + p.arcGap / 2
        for (j, i) in ((i1 + 1)..<spans.count).enumerated() {
            out[i] = right - first - Double(j) * stepA
        }
        for i in i0...i1 where !shown.contains(i) { out[i] = (spans[i].a0 + spans[i].a1) / 2 }
        return out
    }

    // MARK: the frame

    func frame(_ now: Double, _ g0: ArcGeometry) -> HUDFrame {
        pullPx = g0.S
        var f = HUDFrame()
        let L = logic
        let spans = segs
        // a pull starts: the arcs grow in from a little smaller, fading in
        var g = g0
        if L.active, let t0 = L.tStart {
            if !reduceMotion {
                let q = Self.spring(now - t0, response: Self.appearResponse, damping: 0.78)
                let k = Self.appearFrom + (1 - Self.appearFrom) * q
                g.r2 = g0.r0 * k + (g0.r2 - g0.r0)
                g.r0 = g0.r0 * k
            }
            f.alpha = min(1, max(0, (now - t0) / Self.appearFade))
        }
        // let go now = cancel: back inside the ring after a pull (F11), or
        // aimed past an end of the arc -> the arc dims and says so (the x
        // marks past the ends are gone)
        let pullLen = hypot(L.pull.x, L.pull.y)
        let beyond = L.active && L.selection == nil && pullLen >= p.deadZone
            && abs(shown(L) - 90) > p.arcSpan / 2 + p.arcReach
        let armed = L.active && L.selection == nil && L.peak > NodeLogic.cancelMinPeak
        let cancelling = beyond || armed
        f.ringOn = L.active && L.selection == nil && !beyond
        let (_, left) = target(now)
        let sel: NodeLogic.Selection? = L.active ? L.selection : shot?.sel
        let openD: Int? = L.active ? (L.layer == 2 ? L.node : nil)
            : (shot?.sel.window != nil ? shot?.sel.item : nil)
        // fading out after a release
        if !L.active, let s = shot {
            let end = s.t0 + hold
            f.alpha = now < end ? 1 : max(0, 1 - (now - end) / fade)
        } else if !L.active, let s = snap {
            f.alpha = max(0, 1 - (now - s.t0) / Self.snapTime)
        }
        let lit = L.active && L.layer == 1 ? L.slice : nil
        let dotAt = squeezed(spans, r0: g.r0)
        for d in spans.indices {
            let (a0, a1) = spans[d]
            let mid = (a0 + a1) / 2
            let aimed = sel?.item == d
            let faded = (openD != nil && d != openD) || cancelling
            let full = d == openD || (aimed && (!L.opens(d) || !L.active))
            let n = L.opens(d) ? L.count(d) : 0
            // aimed: wider sideways only (the layout); pulled on: grows
            // outward from a fixed inner edge (over); opened: the wOn band
            let width = (d == openD ? g.wOn : g.w)
                + (d < over.count && !(overview && openD == nil) ? over[d] * g.k : 0)
            let rd = g.r0 + (width - g.w) / 2
            // the opened desktop takes the lighter accent while one of its
            // windows is aimed, so the picked window alone is full accent
            let parentOfWindow = d == openD && sel?.item == d && sel?.window != nil
            let style: HUDFrame.Style = parentOfWindow ? .aimed
                : full || (aimed && n == 0) ? .picked
                : aimed ? .aimed : faded ? .faded : d == current ? .current : .idle
            if let a = dotAt[d] {
                f.dots.append(.init(at: g.point(a, g.r0), r: 4, style: style))
                f.bands.append(.init(item: d, path: nil, style: style))
                continue
            }
            let b0 = a0 - p.arcGap / 2, b1 = a1 + p.arcGap / 2
            f.bands.append(.init(item: d, path: g.band(r: rd, a0: b0, a1: b1, width: width,
                                                        corner: p.arcCorner), style: style))
            if b0 - b1 > 7 && d != openD {  // its tile (opened: the windows' take over)
                let big = items[d].icon != nil
                f.tiles.append(.init(at: g.point(mid, rd),
                                     size: g.k * (big ? (aimed || full ? Self.appIconOn : Self.appIcon)
                                               : (aimed || full ? p.iconSizeOn : p.iconSize)),
                                     text: items[d].number, icon: items[d].icon,
                                     bold: aimed || full || d == current, style: style))
            }
            if n > 0 && openD == nil && !overview {
                // a small dot per window just outside the band's outer rim
                // (2026-12-07, user: inside the band they ran into the icons),
                // as the Dock marks running apps; each where its slice is, the
                // slice a click would open in the accent colour. Hidden while a
                // desktop's windows are open (they would sit under that arc).
                let rr = rd + width / 2 + Self.dotOut * g.k
                let over = items[d].windowCount - n  // more windows than slices
                if over > 0 {
                    f.labels.append(.init(at: g.point(mid, rr + 18 * g.k), text: "+\(over)",
                                          style: aimed ? .aimed : faded ? .faded : .idle))
                }
                for k in 0..<n {
                    let on = aimed && lit == k
                    f.dots.append(.init(at: g.point(a0 + (a1 - a0) * (Double(k) + 0.5) / Double(n), rr),
                                        r: on ? 3.0 : aimed ? 2.3 : 2.0,
                                        style: on ? .picked : aimed ? .aimed : faded ? .faded : .idle))
                }
            }
        }
        if let od = openD, let left, L.opens(od) {
            let e = openE(now)
            let r = g.r0 + (g.r2 - g.r0) * e
            let width = g.w2 * (0.6 + 0.4 * e)
            // a neck of glass between the desktop and its windows while they
            // grow out of it, thinning away as they arrive (liquid, as macOS 26
            // menus flow out of their buttons)
            let (pa0, pa1) = spans[od]
            let half = (pa0 - pa1) / 2 * (1 - min(1, e)) * 0.85
            let nIn = g.r0 - g.w / 2 + g.wOn - 4, nOut = r - width / 2 + 4
            if e < 0.97, half > 1.5, nOut - nIn > 3 {
                f.neck = g.band(r: (nIn + nOut) / 2, a0: (pa0 + pa1) / 2 + half,
                                a1: (pa0 + pa1) / 2 - half, width: nOut - nIn, corner: 6)
            }
            for (k, (b0, b1)) in slices(od, e: e, spans: spans, left: left).enumerated() {
                let on = sel == NodeLogic.Selection(item: od, window: k)
                f.windows.append(.init(item: k, path: g.band(r: r, a0: b0 - p.arcGap / 2,
                                                              a1: b1 + p.arcGap / 2, width: width,
                                                              corner: p.arcCorner),
                                       style: on ? .picked : .idle))
                if e > 0.6 {
                    let icons = items[od].windowIcons
                    let big = k < icons.count && icons[k] != nil
                    f.tiles.append(.init(at: g.point((b0 + b1) / 2, r),
                                         size: g.k * (big ? (on ? Self.winIconOn : Self.winIcon)
                                                   : (on ? p.iconSizeOn : p.iconSize) - 2),
                                         text: "\(k + 1)", icon: k < icons.count ? icons[k] : nil,
                                         bold: on, style: on ? .picked : .idle))
                }
            }
        }
        if let od = openD, let left, L.opens(od), openE(now) > 0.6 {
            let over = items[od].windowCount - L.count(od)
            if over > 0 {  // the windows that do not fit: how many, past the end
                let end = left - Double(L.count(od)) * p.sliceAngle
                f.labels.append(.init(at: g.point(end - 20 / g.r2 * 180 / .pi, g.r2),
                                      text: "+\(over)", style: .aimed))
            }
        }
        if L.active, L.layer == 1, let d = L.node, d < items.count, let img = items[d].preview {
            let len = hypot(L.pull.x, L.pull.y)
            let q = max(0, min(1, (len - p.deadZone) / (Self.previewFull - p.deadZone)))
            let (a0, a1) = spans[d]
            let a = (a0 + a1) / 2
            let w = g.previewW * (0.92 + 0.08 * q)
            let h = w * Double(img.height) / Double(max(1, img.width))
            // its near edge just past the desktop arc, out along the aim
            let ar = a * .pi / 180
            let reach = abs(cos(ar)) * w / 2 + abs(sin(ar)) * h / 2
            let c = g.point(a, g.r0 + g.wOn / 2 + Self.previewGap + reach)
            f.preview = (img, CGRect(x: c.x - w / 2, y: c.y - h / 2, width: w, height: h),
                         0.15 + 0.85 * q)
        }
        if overview, L.active, openD == nil {
            overviewArcs(&f, now, g, sel: sel, faded: cancelling)
        }
        // the name capsule (as the Dock labels the icon under the pointer),
        // inside the arc above the centre: what letting go now does
        let at = g.point(90, g.r0 * 0.47)
        if cancelling {
            f.name = .init(title: "Cancel", detail: nil, at: at, cancel: true)
        } else if let s = sel, s.item < items.count {
            f.name = .init(title: title(s), detail: nil, at: at, cancel: false)  // name only (2026-12-06)
        }
        cursor(&f, now, g, spans: spans, sel: sel, left: left)
        return f
    }

    /// The overview: every desktop's windows on the window ring. Groups
    /// in desktop order, each centred on its desktop's resting angle, then
    /// pushed apart just enough not to overlap and kept inside the arc's
    /// ends; the slice angle shrinks below a window arc's when they would
    /// not fit. Grows out like a window arc opening.
    private func overviewArcs(_ f: inout HUDFrame, _ now: Double, _ g: ArcGeometry,
                              sel: NodeLogic.Selection?, faded: Bool) {
        let rest = logic.arcLayout()
        guard let lo0 = rest.last?.right, let hi0 = rest.first?.left, rest.count == items.count else { return }
        let lo = lo0 - Self.overviewReach, hi = hi0 + Self.overviewReach
        let groups = items.indices.compactMap { d -> (d: Int, n: Int)? in
            let n = min(items[d].windowCount, p.childMax)
            return n > 0 ? (d, n) : nil
        }
        guard !groups.isEmpty else { return }
        let gap = Self.overviewGroupGap
        let total = Double(groups.reduce(0) { $0 + $1.n })
        let room0 = hi - lo - gap * Double(groups.count - 1)
        let s = min(p.sliceAngle, room0 * (groups.count > 1 ? Self.overviewFill : 1) / total)
        let wid = groups.map { Double($0.n) * s }
        // Each group's left edge as near its desktop as order and gaps allow
        // (least squares): with c = the room the groups before it take, z =
        // left + c must not rise from one group to the next; pool adjacent
        // violators, then keep it all inside the ring's ends.
        var c = [Double](repeating: 0, count: groups.count)
        for k in 1..<max(1, groups.count) { c[k] = c[k - 1] + wid[k - 1] + gap }
        let want = groups.indices.map { k -> Double in
            let d = groups[k].d
            return (rest[d].left + rest[d].right) / 2 + wid[k] / 2 + c[k]
        }
        var blocks: [(v: Double, w: Double, n: Int)] = []
        for (k, y) in want.enumerated() {
            blocks.append((y, wid[k], 1))
            while blocks.count > 1, blocks[blocks.count - 1].v > blocks[blocks.count - 2].v {
                let b = blocks.removeLast(), a = blocks.removeLast()
                blocks.append(((a.v * a.w + b.v * b.w) / (a.w + b.w), a.w + b.w, a.n + b.n))
            }
        }
        let zHi = hi, zLo = lo + wid[groups.count - 1] + c[groups.count - 1]
        var left: [Double] = []
        for b in blocks {
            for _ in 0..<b.n { left.append(max(zLo, min(zHi, b.v)) - c[left.count]) }
        }
        let e = reduceMotion ? 1 : Self.spring(now - overviewT, response: Self.openResponse,
                                               damping: Self.openDamping)
        let r = g.r0 + (g.r2 - g.r0) * e
        let width = g.w2 * (0.6 + 0.4 * e)
        let room = r * s * .pi / 180  // a slice's length along the ring
        for (k, gr) in groups.enumerated() {
            let lit = !faded && (sel == nil || sel?.item == gr.d)
            let style: HUDFrame.Style = lit ? .idle : .faded
            let icons = items[gr.d].windowIcons
            for w in 0..<gr.n {
                let b0 = left[k] - Double(w) * s, b1 = b0 - s
                f.windows.append(.init(item: w, path: g.band(r: r, a0: b0 - Self.overviewSliceGap / 2,
                                                              a1: b1 + Self.overviewSliceGap / 2,
                                                              width: width,
                                                              corner: min(p.arcCorner, room / 3)),
                                       style: style))
                guard e > 0.6 else { continue }
                let big = w < icons.count && icons[w] != nil
                let size = min(g.k * (big ? Self.winIcon : p.iconSize - 2), room * 0.8)
                f.tiles.append(.init(at: g.point((b0 + b1) / 2, r), size: size, text: "\(w + 1)",
                                     icon: w < icons.count ? icons[w] : nil,
                                     bold: false, style: style))
            }
            let extra = items[gr.d].windowCount - gr.n
            if extra > 0, e > 0.6 {  // windows past the slices (CHILD_MAX)
                let end = left[k] - Double(gr.n) * s
                f.labels.append(.init(at: g.point(end - 14 / g.r2 * 180 / .pi, r), text: "+\(extra)",
                                      style: lit ? .aimed : .faded))
            }
        }
    }

    private func title(_ s: NodeLogic.Selection) -> String {
        let it = items[s.item]
        guard let w = s.window else { return it.title }
        return w < it.windowNames.count ? it.windowNames[w] : "Window \(w + 1)"
    }

    /// The aim as drawn and judged: launch angle + offset, -90 ..< 270.
    private func shown(_ L: NodeLogic) -> Double { L.shown() }

    private func openE(_ now: Double) -> Double {
        if logic.active, logic.layer == 2, let t = logic.tOpen {
            if reduceMotion { return easeOut(min(1, (now - t) / Self.openTime)) }
            return Self.spring(now - t, response: Self.openResponse, damping: Self.openDamping)
        }
        return 1
    }

    /// The Lab's drawn_angle: launch angle + eased offset, turned arcMagnet of
    /// the way to what it picks.
    private func drawnAngle(spans: [(a0: Double, a1: Double)], left: Double?) -> Double {
        let L = logic
        var a = launchAngle(L.pull) + arcOff
        guard let s = L.selection, p.arcMagnet > 0 else { return a }
        let to: Double
        if p.sliceMagnet && L.layer == 1, let sl = L.slice, L.opens(s.item) {
            let (a0, a1) = spans[s.item]
            to = a0 - (a0 - a1) * (Double(sl) + 0.5) / Double(L.count(s.item))
        } else if let w = s.window, L.opens(s.item), let left {
            let sl = slices(s.item, e: 1, spans: spans, left: left)[w]
            to = (sl.0 + sl.1) / 2
        } else {
            to = (spans[s.item].a0 + spans[s.item].a1) / 2
        }
        a += sdiff(to, a) * p.arcMagnet
        return a
    }

    /// A pull length as drawn: past its start the rubber band (OpenStyle.band)
    /// shortens it, else the aim's rubber band (aimSoft) does.
    private func drawnLength(_ L: Double) -> Double {
        if let b = band { return L > b.start ? b.start + (L - b.start) * b.give : L }
        return Self.aimFull * Self.aimSoft(L / Self.aimFull)
    }

    /// Hand position of a pull (the Lab's stone_xy), y down. With the
    /// rubber band, the pull past its start is drawn shortened (it resists).
    private func stone(_ g: ArcGeometry, _ pull: Point, bottom: Double) -> CGPoint {
        let L = hypot(pull.x, pull.y)
        let k0 = L > 1e-9 ? drawnLength(L) / L : 1
        let x = pull.x * k0 * g.S, y = -pull.y * k0 * g.S
        var k = min(1, g.R / max(hypot(x, y), 1e-9))
        if y * k > bottom - 30 - g.oy { k = (bottom - 30 - g.oy) / y }
        return CGPoint(x: g.ox + x * k, y: g.oy + y * k)
    }

    private func cursor(_ f: inout HUDFrame, _ now: Double, _ g: ArcGeometry,
                        spans: [(a0: Double, a1: Double)], sel: NodeLogic.Selection?,
                        left: Double?) {
        let L = logic
        let bottom = g.oy + g.R + 30
        // the cancel ring: the dead zone, grown with the pull (F11)
        f.deadZone = (g.center, drawnLength(L.active ? L.cancelThreshold : p.deadZone) * g.S)
        f.cancelArmed = L.active && L.selection == nil && L.peak > NodeLogic.cancelMinPeak
        f.inkOn = L.active && L.selection != nil
        if let b = band, L.active, L.layer == 1, let n = L.node, L.opens(n) {
            f.tension = max(0, min(1, (hypot(L.pull.x, L.pull.y) - b.start) / (b.open - b.start)))
        }
        f.centerOn = L.active
        if L.active {
            let len = hypot(L.pull.x, L.pull.y)
            // how far the band is stretched past its knee: it thins (aimSoft)
            if band == nil {
                f.stretch = max(0, min(1, (len / Self.aimFull - Self.aimKnee) / (1 - Self.aimKnee)))
            }
            let st = stone(g, L.pull, bottom: bottom)
            let k = hypot(st.x - g.ox, st.y - g.oy)
            let a = drawnAngle(spans: spans, left: left)
            f.hand = g.point(a + 180, k)
            if L.layer > 0 || len >= p.deadZone * 0.5 {
                let edge = (L.layer == 2 ? g.r2 - g.w2 / 2 : g.r0 - g.w / 2) - 7 * g.cursor - 4
                let r = L.layer == 2 ? edge : min(g.r0 * Self.aimSoft(len / Self.aimFull), edge)
                f.aim = g.point(a, r)
            }
        } else if let s = snap {
            let q = (now - s.t0) / Self.snapTime
            let st = stone(g, s.pull, bottom: bottom)
            let k = 1 - easeOut(min(1, q / 0.6))
            f.hand = CGPoint(x: g.ox + (st.x - g.ox) * k, y: g.oy + (st.y - g.oy) * k)
        }
        if !L.active, let s = shot {  // the ball flies, a ring on arrival
            let q = (now - s.t0) / Self.shotTime
            guard q < 1 else { return }
            let spansS = segs
            let target: CGPoint, radius: Double
            if let w = s.sel.window, L.opens(s.sel.item), let left = s.left {
                let sl = slices(s.sel.item, e: 1, spans: spansS, left: left)[w]
                target = g.point((sl.0 + sl.1) / 2, g.r2)
                radius = g.w2 / 2
            } else {
                let (a0, a1) = spansS[s.sel.item]
                target = g.point((a0 + a1) / 2, g.r0)
                radius = g.wOn / 2 + 2
            }
            let from = stone(g, s.pull, bottom: bottom)
            let fly = 0.5
            if q < fly {
                for (lag, r, fade) in [(0.16, 3.5, 0.65), (0.08, 5.0, 0.35), (0.0, 7.0, 0.0)] {
                    let e = easeOut(max(0, q / fly - lag))
                    f.balls.append((CGPoint(x: from.x + (target.x - from.x) * e,
                                            y: from.y + (target.y - from.y) * e), r, 1 - fade))
                }
            }
            let rq = max(0, (q - fly * 0.8) / (1 - fly * 0.8))
            if rq > 0 { f.ring = (target, radius + 3 + 12 * easeOut(rq), 1 - rq) }
        }
    }
}

/// What to draw in one frame (view coordinates, y down).
struct HUDFrame {
    enum Style { case idle, current, aimed, picked, faded }
    struct Band { let item: Int; let path: CGPath?; let style: Style }
    struct Tile {
        let at: CGPoint; let size: Double; let text: String?; let icon: CGImage?
        let bold: Bool; let style: Style
    }
    struct Dot { let at: CGPoint; let r: Double; let style: Style }
    struct Label { let at: CGPoint; let text: String; let style: Style }

    var alpha = 1.0
    var bands: [Band] = []            // one per item, in item order
    var windows: [Band] = []          // the opened desktop's window slices (overview: every desktop's)
    var tiles: [Tile] = []
    var dots: [Dot] = []
    var labels: [Label] = []          // "+N": windows past the slices (CHILD_MAX)
    var deadZone: (CGPoint, Double)?
    var centerOn = false
    var inkOn = false                 // something is aimed: the cursor full white
    var tension = 0.0                 // rubber band: 0 slack .. 1 about to give
    var cancelArmed = false           // inside the cancel ring after a pull: release cancels
    var ringOn = false                // the cancel ring is drawn only while nothing is aimed
    var neck: CGPath?                 // glass between a desktop and its windows as they open
    struct Name { let title: String; let detail: String?; let at: CGPoint; let cancel: Bool }
    var name: Name?                   // the capsule: what letting go now does
    var preview: (CGImage, CGRect, Double)?   // the aimed space's picture, where, how clear
    var stretch = 0.0                 // aim's rubber band: 0 at its knee .. 1 at aimFull
    var hand: CGPoint?
    var aim: CGPoint?
    var balls: [(CGPoint, Double, Double)] = []   // centre, radius, opacity
    var ring: (CGPoint, Double, Double)?
}
