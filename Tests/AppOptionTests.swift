import XCTest

/// The app-only NodeLogic options (2026-12-03, R2's feedback): off they are
/// the Lab's logic (NodeParityTests); on, they do what the feedback asked.
final class AppOptionTests: XCTestCase {
    private func params() throws -> Params {
        let url = try XCTUnwrap(Bundle(for: Self.self).url(forResource: "node_traces",
                                                             withExtension: "json"))
        let root = try XCTUnwrap(JSONSerialization.jsonObject(with: Data(contentsOf: url))
                                 as? [String: Any])
        var p = try JSONDecoder().decode(Params.self,
                                         from: JSONSerialization.data(withJSONObject: root["params"]!))
        p.openMode = .click
        return p
    }

    /// Hold the hand at launch angle a (deg) and pull length L for n frames.
    private func hold(_ l: NodeLogic, _ a: Double, _ L: Double, _ t: inout Double, frames n: Int = 40) {
        let r = a * .pi / 180
        if !l.active {  // the fingers land at the centre: the gesture's origin
            t += 0.008
            l.update(Point(x: 0.5, y: 0.5), now: t)
        }
        for _ in 0..<n {
            t += 0.008
            l.update(Point(x: 0.5 - L * cos(r), y: 0.5 - L * sin(r) * l.p.padAspect), now: t)
        }
    }

    func testAimedSegmentWidensWithItsWindows() throws {
        let p = try params()
        for on in [false, true] {
            let l = NodeLogic(p, windows: [0, 4, 1])
            l.focusByWindows = on
            var t = 100.0
            func aimedWidth(_ a: Double) -> Double {
                hold(l, a, 0.12, &t)
                let s = l.layout().first { $0.item == l.selection!.item }!
                return s.left - s.right
            }
            let app = aimedWidth(170), four = aimedWidth(90)
            if on {
                XCTAssertLessThan(app, four * 0.85, "nothing to open widens less")
            } else {
                XCTAssertEqual(app, four, accuracy: 0.01, "the Lab: all alike")
            }
        }
    }

    func testComingBackHalfwayCancels() throws {
        for (ratio, cancels) in [(nil, false), (0.5, true)] as [(Double?, Bool)] {
            let l = NodeLogic(try params(), windows: [0, 0, 0])
            l.cancelReturn = ratio
            var cancelled = false, selected = false
            l.onCancel = { _, _, _ in cancelled = true }
            l.onSelect = { _, _, _, _ in selected = true }
            var t = 100.0
            hold(l, 90, 0.14, &t)          // aim at the middle item
            XCTAssertEqual(l.selection?.item, 1)
            hold(l, 90, 0.06, &t)          // back to 0.06: below half of 0.14
            t += 0.1
            l.update(nil, now: t)
            XCTAssertEqual(cancelled, cancels, "ratio \(String(describing: ratio))")
            XCTAssertEqual(selected, !cancels)
        }
    }

    func testThreeFingersStayOnTheWindows() throws {
        let l = NodeLogic(try params(), windows: [3, 3])
        l.holdWindows = true
        var t = 100.0
        hold(l, 175, 0.12, &t)              // aim at item 0 (left)
        XCTAssertEqual(l.selection?.item, 0)
        l.press()
        hold(l, 175, 0.12, &t, frames: 2)
        XCTAssertEqual(l.layer, 2)
        hold(l, 5, 0.12, &t)                // turn far right, onto item 1's side
        XCTAssertEqual(l.layer, 2, "held on the opened desktop's windows")
        XCTAssertEqual(l.selection, NodeLogic.Selection(item: 0, window: 2), "the end window")
        hold(l, 5, 0.02, &t)                // the middle: parked, release cancels
        XCTAssertNil(l.selection)
        hold(l, 90, 0.12, &t)               // out again: the windows still
        XCTAssertEqual(l.layer, 2)
        l.closeWindows(now: t)              // a finger put back: the desktops
        XCTAssertEqual(l.layer, 1)
        hold(l, 5, 0.12, &t)                // ...at rest: free to aim at the other one
        XCTAssertEqual(l.selection?.item, 1)
    }

    func testWithoutHoldTheAimSlipsBack() throws {
        let l = NodeLogic(try params(), windows: [3, 3])
        var t = 100.0
        hold(l, 175, 0.12, &t)
        l.press()
        hold(l, 175, 0.12, &t, frames: 2)
        XCTAssertEqual(l.layer, 2)
        hold(l, 5, 0.12, &t)
        XCTAssertEqual(l.layer, 1, "the Lab's v3.1: past the window arc = layer 1")
        XCTAssertEqual(l.selection?.item, 1)
    }
}
