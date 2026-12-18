import Foundation

/// `SlingshotControl --switch-test [reps]`: sends the desktop shortcuts itself
/// (no hands) and times each arrival, like 04_app/measure/m1_switch_test.py. Every
/// target is visited reps times in a random order, then back to the start.
@MainActor
enum SwitchTest {
    private final class Box { var arrived: (Int?, Double?)? }

    static func run(_ s: Switcher, targets n: Int, reps: Int) async {
        guard s.canSwitch else {
            print("cannot switch: Accessibility \(Permissions.accessibility), "
                  + "\(s.desktops) desktops, missing shortcuts \(s.missingShortcuts)")
            return
        }
        let box = Box()
        s.onArrive = { cur, ms in box.arrived = (cur, ms) }
        let start = s.current
        var order: [Int] = []
        for _ in 0..<reps { order += (0..<n).shuffled() }
        var times: [Double] = [], missed = 0, from = start
        print("switch test: \(order.count) switches, layout \(s.layout.home == nil ? "plain" : "with Home")")
        try? await Task.sleep(for: .seconds(1))
        for (k, i) in order.enumerated() where i != from {
            box.arrived = nil
            s.go(to: i)
            let t0 = now()
            while box.arrived == nil && now() - t0 < 2 {
                try? await Task.sleep(for: .milliseconds(1))
            }
            if let (cur, ms) = box.arrived, cur == i, let ms {
                times.append(ms)
                print("  \(k + 1)/\(order.count)  \(s.layout.label(from)) -> "
                      + "\(s.layout.label(i))  " + String(format: "%.0f ms", ms))
            } else {
                missed += 1
                print("  \(k + 1)/\(order.count)  \(s.layout.label(i)): MISSED")
            }
            from = s.current
            try? await Task.sleep(for: .milliseconds(800))  // let the slide end
        }
        if let start, start != s.current { s.go(to: start) }
        try? await Task.sleep(for: .seconds(1))
        let sorted = times.sorted()
        if !sorted.isEmpty {
            print(String(format: "arrived %d / %d, median %.0f ms (min %.0f, max %.0f)",
                         sorted.count, sorted.count + missed, sorted[sorted.count / 2],
                         sorted.first!, sorted.last!))
        } else {
            print("arrived 0 / \(missed)")
        }
    }
}
