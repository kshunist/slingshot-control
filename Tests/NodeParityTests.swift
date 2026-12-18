import XCTest

/// The Swift NodeLogic must decide exactly what the Lab's NodeLogic decides
/// (03_lab/slingshot_lab_v3.py, variant v3.1): Resources/node_traces.json
/// (tools/make_traces.py) holds random gestures on random menus with the
/// Lab's state every frame and every event.
final class NodeParityTests: XCTestCase {
    private static let tolerance = 1e-9

    private func load() throws -> (Params, [[String: Any]]) {
        let url = try XCTUnwrap(Bundle(for: Self.self)
            .url(forResource: "node_traces", withExtension: "json"))
        let root = try XCTUnwrap(JSONSerialization.jsonObject(
            with: Data(contentsOf: url)) as? [String: Any])
        let params = try JSONDecoder().decode(
            Params.self, from: JSONSerialization.data(withJSONObject: root["params"]!))
        return (params, try XCTUnwrap(root["traces"] as? [[String: Any]]))
    }

    private func num(_ v: Any) -> Double { (v as! NSNumber).doubleValue }
    private func int(_ v: Any) -> Int { (v as! NSNumber).intValue }

    func testNodeLogicMatchesLab() throws {
        let (base, traces) = try load()
        var frameCount = 0, eventCount = 0, failures = 0
        for (n, trace) in traces.enumerated() {
            var p = base
            p.openMode = Params.OpenMode(rawValue: trace["mode"] as! String)!
            let logic = NodeLogic(p, windows: (trace["windows"] as! [Any]).map(int))
            var events: [[Double]] = []
            func info(_ i: NodeLogic.Info) -> [Double] {
                [Double(i.layer), i.openS ?? -1, Double(i.backs), Double(i.snaps)]
            }
            logic.onSelect = { s, pull, dur, i in
                events.append([1, Double(s.item), Double(s.window ?? -1),
                               pull.x, pull.y, dur] + info(i))
            }
            logic.onCancel = { pull, dur, i in
                events.append([0, -1, -1, pull.x, pull.y, dur] + info(i))
            }
            let states = trace["states"] as! [[Any]]
            let shown = trace["shown"] as! [Any]
            for (k, f) in (trace["frames"] as! [[Any]]).enumerated() {
                if int(f[3]) == 1 { logic.press() }
                let c: Point? = (f[1] is NSNull) ? nil : Point(x: num(f[1]), y: num(f[2]))
                logic.update(c, now: num(f[0]))
                let got = [logic.layer, logic.node ?? -1,
                           logic.selection?.window ?? -1, logic.slice ?? -1]
                let want = states[k].map(int)
                if got != want {
                    XCTFail("trace \(n) frame \(k): layer/node/window/slice \(got) != \(want)")
                    failures += 1
                }
                if logic.active, abs(logic.shown() - num(shown[k])) > Self.tolerance {
                    XCTFail("trace \(n) frame \(k): shown \(logic.shown()) != \(num(shown[k]))")
                    failures += 1
                }
                frameCount += 1
                if failures > 20 { return }
            }
            let expected = (trace["events"] as! [[Any]]).map { e in
                [(e[0] as! String) == "select" ? 1.0 : 0.0] + e.dropFirst().map(num)
            }
            XCTAssertEqual(events.count, expected.count, "trace \(n): event count")
            for (e, x) in zip(events, expected) {
                for j in [0, 1, 2, 6, 8, 9] {
                    XCTAssertEqual(e[j], x[j], "trace \(n): event field \(j)")
                }
                for j in [3, 4, 5, 7] {
                    XCTAssertLessThanOrEqual(abs(e[j] - x[j]), Self.tolerance,
                                             "trace \(n): event value \(j)")
                }
                eventCount += 1
            }
        }
        print("node parity: \(traces.count) traces, \(frameCount) frames, \(eventCount) events")
    }

    func testArcLayoutStaysInsideTheRestArc() throws {
        let (p, _) = try load()
        for n in 2...10 {
            let logic = NodeLogic(p, windows: Array(repeating: 3, count: n))
            let edge = logic.arcEdge
            for focus in 0..<n {
                let spans = logic.arcLayout(focus: focus, center: logic.angles[focus],
                                            half: logic.tolerance * p.arcFocus)
                XCTAssertEqual(spans.count, n)
                for s in spans {
                    XCTAssertLessThanOrEqual(s.left, 180 + edge + 1e-9, "n \(n) focus \(focus)")
                    XCTAssertGreaterThanOrEqual(s.right, -edge - 1e-9, "n \(n) focus \(focus)")
                }
            }
        }
    }

    func testPythonHelpers() {
        XCTAssertEqual(pyMod(-30, 360), 330)
        XCTAssertEqual(sdiff(350, 10), -20)
        XCTAssertEqual(sdiff(10, 350), 20)
        XCTAssertEqual(launchAngle(Point(x: 0, y: -0.1)), 90)  // pull down = up
        XCTAssertEqual(pySum([0.1, 0.1, 0.1, 0.1, 0.1, 0.1, 0.1, 0.1, 0.1, 0.1]), 1.0)
        XCTAssertEqual(pySum([1e100, 1.0, -1e100, 1.0]), 2.0)
    }
}
