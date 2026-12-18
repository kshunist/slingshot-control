import Foundation

/// Port of NodeLogic in 03_lab/slingshot_lab_v3.py (CHILD_LAYOUT "arc", the
/// v3.1 values), line by line, with arc_layout() and the arc's pickers.
/// Tests/NodeParityTests.swift replays the Lab's own decisions
/// (tools/make_traces.py) frame by frame.
///
/// Items = the layer-1 segments left to right (index 0 ...): desktops and
/// full-screen app spaces. `windows[i]` = windows of item i (0 = an empty
/// desktop; an app space counts 1). Item i has max(1, windows) entries (the
/// Lab's stand-in for an empty desktop) and opens a window arc (layer 2) when
/// it has 2 or more. Selection: (item, window index or nil = the space).
///
/// Coordinates: x in 0...1 left to right, y in 0...1 bottom to top (as
/// MultitouchSupport). Feed the centroid of the aiming fingers each frame.
final class NodeLogic {
    struct Selection: Equatable, Sendable {
        let item: Int
        let window: Int?
    }

    /// A layer-1 segment: shown angles, left end (larger) and right end.
    struct Span: Equatable, Sendable {
        let item: Int
        let left: Double
        let right: Double
    }

    struct Info: Sendable {
        let layer: Int          // of the pick: 1 = a space, 2 = a window, 0 = cancel
        let openS: Double?      // first opening, s after the touch
        let backs: Int          // layer 2 -> 1
        let snaps: Int          // aimed selection changes
        let openMode: Params.OpenMode
        let spans: [Span]       // the layout judged at the release (to draw it)
        let arcLeft: Double?    // the window arc's left end then (layer 2)
    }

    private(set) var p: Params

    /// Change the opening (the app's menu: click / pull / press), not during
    /// a gesture. The Lab's values otherwise stay as exported.
    func setOpening(_ mode: Params.OpenMode, openPull: Double) {
        guard !active else { return }
        p.openMode = mode
        p.openPull = openPull
    }
    private(set) var windows: [Int] = []
    private(set) var angles: [Double] = []   // item directions, left -> right
    private(set) var tolerance = 90.0        // half the angle between two items

    var onSelect: (Selection, Point, Double, Info) -> Void = { _, _, _, _ in }
    var onCancel: (Point, Double, Info) -> Void = { _, _, _ in }

    private(set) var active = false
    private(set) var anchor: Point?
    private(set) var smooth: Point?
    private(set) var pull = Point(x: 0, y: 0)  // hand travel (aspect-corrected)
    private(set) var tStart: Double?
    private(set) var layer = 0                 // 0 none, 1 a space aimed, 2 windows open
    private(set) var node: Int?                // aimed item
    private(set) var child: Int?               // aimed window (layer 2)
    private(set) var slice: Int?               // window lit in layer 1
    /// (item, centre, half) of the last opened segment: the layout keeps it
    private(set) var frozen: (item: Int, center: Double, half: Double)?
    private(set) var offset = 0.0              // shown aim = hand's launch angle + this
    private(set) var arcLeft: Double?          // shown angle of the window arc's left end
    private(set) var arcX: Double?             // the aim on it, in windows from the left
    private(set) var tOpen: Double?
    private(set) var firstOpen: Double?
    private var dwellT0: Double?
    private var armed = true
    private var pressReq = false
    private(set) var speed = 0.0               // pad widths / s
    private(set) var backs = 0
    private(set) var snaps = 0
    private var prevSlice: Int?
    private var lastSel: Selection?
    private var trail: [(t: Double, pull: Point)] = []

    // App-only options (2026-12-03, R2's feedback F8-F11; not in the Lab, all
    // off by default, so the Lab parity holds):
    /// F9: in layer 2 the aim stays on the opened desktop's windows - past the
    /// ends of the window arc it keeps the end window, it never slips back to
    /// layer 1 (closeWindows does that)
    var holdWindows = false
    /// F11: coming back this share of the longest pull cancels (the dead zone
    /// grows with the pull, once the pull passed cancelMinPeak): no need to
    /// push four fingers all the way back
    var cancelReturn: Double?
    static let cancelMinPeak = 0.08
    /// 2026-12-06 (user: "every aimed segment widens as much, a full-screen
    /// app as a desktop with four windows"): the aimed segment widens with
    /// what it holds - nothing to open 1.1x, two windows 1.24x, three or more
    /// ARC_FOCUS (1.4x). Judged as drawn (the layout is both).
    var focusByWindows = false

    /// How much longer item i is drawn and judged while aimed.
    func focus(_ i: Int) -> Double {
        guard focusByWindows else { return p.arcFocus }
        let n = opens(i) ? count(i) : 0
        let k = n >= 3 ? 1.0 : n == 2 ? 0.6 : 0.25
        return 1 + (p.arcFocus - 1) * k
    }
    private(set) var peak = 0.0          // longest pull this gesture
    private(set) var parked = false      // holdWindows: inside the cancel ring

    /// The pull length below which nothing is aimed (release = cancel).
    var cancelThreshold: Double {
        guard let r = cancelReturn, peak > Self.cancelMinPeak else { return p.deadZone }
        return max(p.deadZone, r * peak)
    }

    /// Nothing aimed at this pull length. The Lab: the dead zone, an aimed
    /// item holding deadHysteresis more. Grown (F11): the aim drops as soon
    /// as the hand is back inside the ring (subtracting the hysteresis there
    /// made the ring no bigger than the dead zone), and takes deadHysteresis
    /// past it to come back.
    private func outOfReach(_ len: Double, aimed: Bool) -> Bool {
        let t = cancelThreshold
        if t > p.deadZone { return len < (aimed ? t : t + p.deadHysteresis) }
        return len < p.deadZone - (aimed ? p.deadHysteresis : 0)
    }

    /// F8: back from the windows to the desktops (a finger put back).
    func closeWindows(now: Double) {
        guard active, layer == 2 else { return }
        // the desktops at rest again: free to aim at any of them (the
        // stretched layout kept from the opening held the aim on this one)
        parked = false
        frozen = nil
        offset = 0
        back(now)
    }
    private var history: [(t: Double, pull: Point, sel: Selection?, layer: Int,
                           spans: [Span], arcLeft: Double?)] = []

    init(_ p: Params, windows: [Int]) {
        self.p = p
        setItems(windows)
        reset()
    }

    /// The items to aim at (the Lab's apply_setup); not during a gesture.
    func setItems(_ windows: [Int]) {
        self.windows = windows.map { max(0, min(p.childMax, $0)) }
        let n = windows.count
        angles = n <= 1 ? [90.0]
            : (0..<n).map { k in 90.0 + p.arcSpan / 2 - p.arcSpan * Double(k) / Double(n - 1) }
        tolerance = n > 1 ? p.arcSpan / Double(n - 1) / 2 : 90.0
    }

    func reset() {
        active = false
        anchor = nil
        smooth = nil
        pull = Point(x: 0, y: 0)
        tStart = nil
        layer = 0
        node = nil
        child = nil
        slice = nil
        frozen = nil
        offset = 0
        arcLeft = nil
        arcX = nil
        tOpen = nil
        firstOpen = nil
        dwellT0 = nil
        armed = true
        pressReq = false
        speed = 0
        backs = 0
        snaps = 0
        prevSlice = nil
        lastSel = nil
        trail.removeAll()
        history.removeAll()
        peak = 0
        parked = false
    }

    /// What a release now would pick.
    var selection: Selection? {
        if parked { return nil }
        if layer == 2, let node { return Selection(item: node, window: child) }
        if layer == 1, let node { return Selection(item: node, window: nil) }
        return nil
    }

    /// Entries of item i (window arc slices), at most childMax.
    func count(_ i: Int) -> Int { min(max(1, windows[i]), p.childMax) }

    /// Item i has a window arc to open.
    func opens(_ i: Int) -> Bool { count(i) >= 2 }

    // MARK: frames

    /// centroid: while the gesture fingers are down, else nil (= release).
    func update(_ centroid: Point?, now: Double) {
        if let c = centroid {
            if !active {
                active = true
                anchor = c
                smooth = c
                tStart = now
            }
            let a = layer == 2 ? p.smoothingL2 : p.smoothing
            let s = smooth!, o = anchor!
            let sm = Point(x: a * c.x + (1 - a) * s.x, y: a * c.y + (1 - a) * s.y)
            smooth = sm
            pull = Point(x: sm.x - o.x, y: (sm.y - o.y) / p.padAspect)
            peak = max(peak, hypot(pull.x, pull.y))
            trail.append((now, pull))
            while trail.count > 1 && trail[0].t < now - 0.1 {
                trail.removeFirst()
            }
            let (t0, p0) = trail[0]
            speed = now > t0 ? hypot(p0.x - pull.x, p0.y - pull.y) / (now - t0) : 0.0
            if layer == 2 {
                layer2(now)
            } else {
                layer1(now)
            }
            let s1 = selection
            if let s1 {
                if let lastSel, s1 != lastSel { snaps += 1 }
                lastSel = s1
            }
            history.append((now, pull, s1, layer, layout(), layer == 2 ? arcLeft : nil))
            // keep the newest sample that is at least releaseLookback old
            while history.count > 1 && history[1].t <= now - p.releaseLookback {
                history.removeFirst()
            }
        } else if active {  // released
            // lifting fingers drags the centroid, so judge from just before it
            let h = history[0]
            let dur = now - tStart!
            let info = Info(layer: h.sel != nil ? h.layer : 0, openS: firstOpen,
                            backs: backs, snaps: snaps, openMode: p.openMode,
                            spans: h.spans, arcLeft: h.arcLeft)
            if let sel = h.sel {
                onSelect(sel, h.pull, dur, info)
            } else {
                onCancel(h.pull, dur, info)
            }
            reset()
        }
    }

    /// Cancel the gesture now, whatever is aimed (the app's rubber band: one
    /// finger lifted). Not in the Lab; the release path is unchanged.
    func cancel(now: Double) {
        guard active, let t0 = tStart else { return }
        let info = Info(layer: 0, openS: firstOpen, backs: backs, snaps: snaps,
                        openMode: p.openMode, spans: layout(), arcLeft: nil)
        onCancel(pull, now - t0, info)
        reset()
    }

    /// A trackpad click (click / thumb opening): opens the aimed desktop's
    /// windows at the next frame.
    func press() {
        if active && layer == 1 { pressReq = true }
    }

    // MARK: layout

    /// The Lab's arc_edge(): degrees past 0 / 180 the arc may reach.
    var arcEdge: Double {
        guard let r = p.layoutReach else { return p.arcReach }
        return tolerance + r
    }

    /// The Lab's arc_layout(): the segments' shown angles, in the Lab's order
    /// (focus first, then its left neighbours nearest first, then its right).
    func arcLayout(focus: Int? = nil, center: Double = 0, half: Double = 0,
                   pad: Double = 0) -> [Span] {
        let t = tolerance
        guard let focus else {
            return angles.enumerated().map { Span(item: $0, left: $1 + t, right: $1 - t) }
        }
        let edge = arcEdge
        let hi = 90 + p.arcSpan / 2 + edge, lo = 90 - p.arcSpan / 2 - edge
        let half = min(half, (hi - lo) / 2)
        let cHi = 90 + p.arcSpan / 2 + edge - half
        let cLo = 90 - p.arcSpan / 2 - edge + half
        let center = max(cLo, min(cHi, center))
        let a0 = center + half, a1 = center - half
        var out = [Span(item: focus, left: a0, right: a1)]

        func widths(_ n: Int, _ room0: Double) -> [Double] {
            let ws = (0..<n).map { k in 2 * t + (k == 0 ? pad : 0.0) }
            if p.layoutReach == nil {
                var room = room0, res: [Double] = []
                for w0 in ws {
                    let w = max(0.0, min(w0, room))
                    res.append(w)
                    room -= w
                }
                return res
            }
            let room = max(0.0, room0)
            if ws.isEmpty || pySum(ws) <= room { return ws }
            if pad == 0 {  // layer 1 (nothing opened): all on that side alike
                let total = pySum(ws)
                return ws.map { $0 * room / total }
            }
            let first = min(ws[0], room), rest = pySum(ws.dropFirst())
            let k = rest > 0 ? (room - first) / rest : 0.0
            return [first] + ws.dropFirst().map { $0 * k }
        }

        var e = a0
        let left = Array((0..<focus).reversed())           // nearest first
        for (d, w) in zip(left, widths(left.count, hi - a0)) {
            out.append(Span(item: d, left: e + w, right: e))
            e += w
        }
        e = a1
        let right = Array((focus + 1)..<angles.count)      // nearest first
        for (d, w) in zip(right, widths(right.count, a1 - lo)) {
            out.append(Span(item: d, left: e, right: e - w))
            e -= w
        }
        return out
    }

    /// The layer-1 layout now: the opened segment stretched (frozen), else the
    /// aimed one arcFocus longer, else at rest.
    func layout() -> [Span] {
        if let f = frozen {
            return arcLayout(focus: f.item, center: f.center, half: f.half, pad: p.neighborPad)
        }
        if layer >= 1, let node {
            return arcLayout(focus: node, center: angles[node], half: tolerance * focus(node))
        }
        return arcLayout()
    }

    private func span(_ spans: [Span], _ i: Int) -> Span {
        spans.first { $0.item == i }!
    }

    /// The shown aim angle (the hand's launch angle + offset), -90 ..< 270.
    func shown() -> Double {
        90 + sdiff(launchAngle(pull) + offset, 90)
    }

    // MARK: layer 1

    private func pickArc(_ current: Int?) -> Int? {
        if outOfReach(hypot(pull.x, pull.y), aimed: current != nil) {
            return nil
        }
        let a = shown()
        if abs(a - 90) > p.arcSpan / 2 + p.arcReach + (current != nil ? p.edgeHold : 0) {
            return nil
        }
        let spans = layout()
        let h = p.angleHysteresis / 2
        if let current {
            let s = span(spans, current)
            if s.right - h <= a && a <= s.left + h { return current }
        }
        let live = spans.filter { $0.left - $0.right > 0.5 }
        let hit = live.first { $0.right <= a && a <= $0.left }?.item
        if let f = frozen {
            if hit == nil || abs(hit! - f.item) > 1 {
                // past the opened desktop's neighbours: let go of the stretch
                frozen = nil
                offset = 0.0
                return pickArc(nil)
            }
        }
        if let hit { return hit }
        var best: Span?, bestD = Double.infinity
        for s in live {
            let d = min(abs(a - s.left), abs(a - s.right))
            if d < bestD { best = s; bestD = d }
        }
        return best?.item
    }

    private func layer1(_ now: Double) {
        let nd = pickArc(layer == 1 ? node : nil)
        if nd == nil && frozen != nil && p.layoutReach != nil {
            frozen = nil  // back in the middle: the stretch lets go at once
            offset = 0.0
        }
        if nd != node || nd == nil || speed >= p.dwellSpeed {
            dwellT0 = now  // dwell = resting on one node
        }
        let same = nd == node
        node = nd
        layer = nd != nil ? 1 : 0
        slice = nil
        if let nd, opens(nd) {
            let s = span(layout(), nd)
            let pos = (s.left - shown()) / max(1e-6, s.left - s.right) * Double(count(nd))
            slice = pickSlice(nd, pos, same ? prevSlice : nil)
        }
        prevSlice = slice
        if hypot(pull.x, pull.y) < p.openPull { armed = true }
        let opening = nd != nil && canOpen(nd!, now)
        pressReq = false  // a click counts only on the frame after it
        guard opening, let nd else { return }
        layer = 2
        child = nil
        tOpen = now
        if firstOpen == nil { firstOpen = now - tStart! }
        // the segment stretches to the window arc
        let n = count(nd)
        let k = slice ?? 0
        let s = span(layout(), nd)
        let pos = (s.left - shown()) / max(1e-6, s.left - s.right) * Double(n)
        let x = max(Double(k) + p.sliceEdge, min(Double(k + 1) - p.sliceEdge, pos))
        let mid = (s.left + s.right) / 2
        var still = shown() + x * p.sliceAngle - Double(n) * p.sliceAngle / 2
        if p.neighborPad != 0 && (nd == 0 || nd == angles.count - 1) {
            // v3.1, the end desktops: the window arc always goes to the end
            still = nd == 0 ? 1e3 : -1e3
        }
        let f = (item: nd, center: mid + p.arcAnchor * (still - mid),
                 half: Double(n) * p.sliceAngle / 2)
        frozen = f
        let left = span(arcLayout(focus: f.item, center: f.center, half: f.half,
                                  pad: p.neighborPad), nd).left
        arcLeft = left
        // the aim keeps its window: shown = arcLeft - x slices
        offset += (left - x * p.sliceAngle) - shown()
        arcX = x
        child = k
    }

    private func canOpen(_ i: Int, _ now: Double) -> Bool {
        if !opens(i) { return false }  // one window: nothing to open
        switch p.openMode {
        case .click, .thumb: return pressReq
        case .none: return false
        case .dwell, .pull, .both:
            let dwell = now - dwellT0! >= p.dwell
            let pl = armed && hypot(pull.x, pull.y) >= p.openPull
            return p.openMode == .dwell ? dwell : p.openMode == .pull ? pl : (dwell || pl)
        }
    }

    // MARK: layer 2

    private func layer2(_ now: Double) {
        let d = node!
        let len = hypot(pull.x, pull.y)
        if holdWindows {  // F9: stay on these windows; the middle = cancel
            parked = outOfReach(len, aimed: !parked)
            if parked { return }
            let n = count(d)
            let x = min(Double(n), max(0, (arcLeft! - shown()) / p.sliceAngle))
            arcX = x
            child = pickRow(d, x - 0.5, child)
            return
        }
        // back to the middle (with the dead zone's hysteresis)
        if outOfReach(len, aimed: true) {
            back(now)
            return
        }
        // turning left (+) moves toward window 1, sliceAngle a window
        let x = (arcLeft! - shown()) / p.sliceAngle
        arcX = x
        let n = count(d)
        if !(-p.arcBack / p.sliceAngle <= x && x <= Double(n) + p.arcBack / p.sliceAngle) {
            back(now)
            return
        }
        child = pickRow(d, x - 0.5, child)
    }

    private func back(_ now: Double) {
        layer = 1
        child = nil
        arcX = nil  // the layout and offset stay (frozen)
        backs += 1
        armed = hypot(pull.x, pull.y) < p.openPull
        dwellT0 = now
        layer1(now)
    }

    /// Layer 1: the window slice of segment d at pos (slices from its left end).
    private func pickSlice(_ d: Int, _ pos0: Double, _ current: Int?) -> Int {
        let n = count(d)
        let pos = pos0 - 0.5  // 0 = middle of slice 1
        if let current, abs(pos - Double(current)) <= 0.5 + p.sliceHold { return current }
        return Int(max(0, min(Double(n - 1), (pos + 0.5).rounded(.down))))
    }

    /// Layer 2: the window at pos (0 = window 1), holding the current one
    /// rowHold past halfway.
    private func pickRow(_ d: Int, _ pos: Double, _ current: Int?) -> Int {
        let n = count(d)
        if let current, current < n, abs(pos - Double(current)) <= 0.5 + p.rowHold {
            return current
        }
        return Int(max(0, min(Double(n - 1), (pos + 0.5).rounded(.down))))
    }
}
