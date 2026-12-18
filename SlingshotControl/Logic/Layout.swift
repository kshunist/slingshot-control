import Foundation

/// Targets <-> macOS desktop numbers. Plain: Desktop n = target n-1. With one
/// desktop more than targets, the experiment's layout: Mission Control order
/// 1-5, Home, 6-10 (the demo's ROW), so Home is macOS Desktop 6.
struct Layout: Sendable, Equatable {
    let row: [Int]      // target index (or home) at each macOS desktop
    let home: Int?      // index used for Home, nil = no Home desktop

    static func plain(_ n: Int) -> Layout { Layout(row: Array(0..<n), home: nil) }

    static func withHome(_ n: Int) -> Layout {
        Layout(row: Array(0..<n / 2) + [n] + Array(n / 2..<n), home: n)
    }

    /// The layout the desktops on this Mac call for.
    static func detect(targets n: Int, desktops: Int) -> Layout {
        desktops == n + 1 ? withHome(n) : plain(n)
    }

    func desktop(of i: Int) -> Int? { row.firstIndex(of: i).map { $0 + 1 } }

    func target(at n: Int?) -> Int? {
        guard let n, n >= 1, n <= row.count else { return nil }
        return row[n - 1]
    }

    func label(_ i: Int?) -> String {
        guard let i else { return "a full-screen app" }
        return i == home ? "Home" : "Desktop \(i + 1)"
    }
}
