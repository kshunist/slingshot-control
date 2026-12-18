import Foundation

struct Point: Sendable, Equatable {
    var x: Double
    var y: Double
}

// Python's float semantics, so judgements match the demo to the last bit.

/// Python `a % b`: the result has the sign of b.
func pyMod(_ a: Double, _ b: Double) -> Double {
    let r = fmod(a, b)
    return r != 0 && (r < 0) != (b < 0) ? r + b : r
}

func angleDiff(_ a: Double, _ b: Double) -> Double {
    abs(pyMod(a - b + 180, 360) - 180)
}

/// Launch direction in degrees: opposite of the pull.
func launchAngle(_ pull: Point) -> Double {
    pyMod(atan2(-pull.y, -pull.x) * (180.0 / .pi), 360)
}

/// Signed a - b in degrees, -180 ..< 180 (+ = counterclockwise), as the Lab's
/// sdiff.
func sdiff(_ a: Double, _ b: Double) -> Double {
    pyMod(a - b + 180.0, 360.0) - 180.0
}

/// Python 3.12+ `sum()` of floats: Neumaier compensated summation from 0.
func pySum(_ xs: some Sequence<Double>) -> Double {
    var total = 0.0, c = 0.0
    for x in xs {
        let t = total + x
        if abs(total) >= abs(x) {
            c += (total - t) + x
        } else {
            c += (x - t) + total
        }
        total = t
    }
    if c != 0 && c.isFinite { total += c }
    return total
}

/// Seconds since 1970 (the touch frames' clock).
func now() -> Double { Date().timeIntervalSince1970 }

func easeOut(_ p: Double) -> Double { 1 - pow(1 - p, 3) }
