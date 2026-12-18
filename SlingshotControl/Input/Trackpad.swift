import Foundation

// Raw trackpad touches from the private MultitouchSupport framework, the same
// calls and finger layout as MacTrackpad in 03_lab/slingshot_lab.py.

struct MTPoint { var x: Float; var y: Float }
struct MTReadout { var pos: MTPoint; var vel: MTPoint }

/// One finger as the framework reports it (96 bytes, C layout).
struct MTFinger {
    var frame: Int32
    var timestamp: Double
    var identifier: Int32
    var state: Int32
    var fingerID: Int32
    var handID: Int32
    var normalized: MTReadout
    var size: Float
    var zero1: Int32
    var angle: Float
    var majorAxis: Float
    var minorAxis: Float
    var absolute: MTReadout
    var zero2: (Int32, Int32)
    var density: Float
}

/// A finger in normalized pad coordinates: x 0...1 left to right, y 0...1
/// bottom to top.
struct Touch: Sendable {
    var id: Int32
    var x: Float
    var y: Float
    var state: Int32

    /// 3 = make touch, 4 = touching (as TOUCHING_STATES in the demo)
    var isDown: Bool { state == 3 || state == 4 }
}

/// Written by the framework's callback thread, read by the main thread.
final class TouchStore: @unchecked Sendable {
    private let lock = NSLock()
    private var fingers: [Touch] = []
    private var frameCount = 0

    func store(_ snapshot: [Touch]) {
        lock.lock()
        fingers = snapshot
        frameCount += 1
        lock.unlock()
    }

    func snapshot() -> (fingers: [Touch], frames: Int) {
        lock.lock()
        defer { lock.unlock() }
        return (fingers, frameCount)
    }
}

let touchStore = TouchStore()

// device, fingers (MTFinger array), count, timestamp, frame
private typealias ContactCallback = @convention(c) (
    UnsafeMutableRawPointer?, UnsafeMutableRawPointer?, Int32, Double, Int32
) -> Int32
private typealias CreateList = @convention(c) () -> UnsafeMutableRawPointer?
private typealias RegisterCallback = @convention(c) (UnsafeMutableRawPointer?, ContactCallback) -> Void
private typealias StartDevice = @convention(c) (UnsafeMutableRawPointer?, Int32) -> Void

private let contactCallback: ContactCallback = { _, data, count, _, _ in
    var snapshot: [Touch] = []
    if let data {
        let fingers = data.assumingMemoryBound(to: MTFinger.self)
        snapshot.reserveCapacity(Int(count))
        for i in 0..<Int(count) {
            let f = fingers[i]
            snapshot.append(Touch(id: f.identifier, x: f.normalized.pos.x,
                                  y: f.normalized.pos.y, state: f.state))
        }
    }
    touchStore.store(snapshot)
    return 0
}

enum Trackpad {
    enum Failure: Error, CustomStringConvertible {
        case layout, framework, symbol(String), noDevice

        var description: String {
            switch self {
            case .layout: "MTFinger is \(MemoryLayout<MTFinger>.stride) bytes, not 96"
            case .framework: "MultitouchSupport.framework did not load"
            case .symbol(let name): "MultitouchSupport has no \(name)"
            case .noDevice: "no multitouch device found"
            }
        }
    }

    /// Starts every multitouch device; returns how many.
    static func start() throws -> Int {
        guard MemoryLayout<MTFinger>.stride == 96 else { throw Failure.layout }
        let path = "/System/Library/PrivateFrameworks/MultitouchSupport.framework/MultitouchSupport"
        guard let lib = dlopen(path, RTLD_NOW) else { throw Failure.framework }
        func symbol<T>(_ name: String, as: T.Type) throws -> T {
            guard let p = dlsym(lib, name) else { throw Failure.symbol(name) }
            return unsafeBitCast(p, to: T.self)
        }
        let createList = try symbol("MTDeviceCreateList", as: CreateList.self)
        let register = try symbol("MTRegisterContactFrameCallback", as: RegisterCallback.self)
        let startDevice = try symbol("MTDeviceStart", as: StartDevice.self)

        guard let raw = createList() else { throw Failure.noDevice }
        let devices = Unmanaged<CFArray>.fromOpaque(raw).takeUnretainedValue()
        let count = CFArrayGetCount(devices)
        guard count > 0 else { throw Failure.noDevice }
        for i in 0..<count {
            let device = UnsafeMutableRawPointer(mutating: CFArrayGetValueAtIndex(devices, i))
            register(device, contactCallback)
            startDevice(device, 0)
        }
        return count
    }
}
