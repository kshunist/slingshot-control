import Foundation

/// The app's own anonymous use record (A7, 2026-12-02), for Demo Day and
/// field use: one row per pull and one per arrival. No app names, window
/// titles, window or space ids - only kinds, counts and times.
/// File: ~/Library/Application Support/SlingshotControl/usage_log.csv
@MainActor
final class UsageLog {
    static let fields = ["time", "version", "event", "kind", "layer", "item", "items",
                         "windows", "here", "duration_s", "open_s", "backs", "snaps",
                         "method", "arrive_ms", "open_style"]

    let url: URL
    private var handle: FileHandle?
    private let version: String
    var style = ""                         // OpenStyle in use

    init(version: String) {
        self.version = version
        let dir = FileManager.default.urls(for: .applicationSupportDirectory, in: .userDomainMask)[0]
            .appendingPathComponent("SlingshotControl", isDirectory: true)
        url = dir.appendingPathComponent("usage_log.csv")
        try? FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true)
        // an older header (fewer columns): keep that file aside, start anew
        if let head = try? String(contentsOf: url, encoding: .utf8).split(separator: "\n").first,
           head != Self.fields.joined(separator: ",") {
            let old = dir.appendingPathComponent("usage_log_old_\(Int(Date().timeIntervalSince1970)).csv")
            try? FileManager.default.moveItem(at: url, to: old)
        }
        if !FileManager.default.fileExists(atPath: url.path) {
            try? (Self.fields.joined(separator: ",") + "\n").write(to: url, atomically: true,
                                                                    encoding: .utf8)
        }
        handle = try? FileHandle(forWritingTo: url)
        _ = try? handle?.seekToEnd()
    }

    private func write(_ values: [String: String]) {
        let row = Self.fields.map { values[$0] ?? "" }.joined(separator: ",") + "\n"
        try? handle?.write(contentsOf: Data(row.utf8))
    }

    private static let stamp: DateFormatter = {
        let f = DateFormatter()
        f.dateFormat = "yyyy-MM-dd HH:mm:ss.SSS"
        return f
    }()

    private func base(_ event: String) -> [String: String] {
        ["time": Self.stamp.string(from: Date()), "version": version, "event": event,
         "open_style": style]
    }

    /// A release that picked something (kind: desktop / app / window).
    func pick(kind: String, item: Int, of items: Int, windows: Int, here: Bool,
              duration: Double, info: NodeLogic.Info) {
        var v = base("select")
        v["kind"] = kind
        v["layer"] = "\(info.layer)"
        v["item"] = "\(item + 1)"
        v["items"] = "\(items)"
        v["windows"] = "\(windows)"
        v["here"] = here ? "1" : "0"
        v["duration_s"] = String(format: "%.3f", duration)
        v["open_s"] = info.openS.map { String(format: "%.3f", $0) } ?? ""
        v["backs"] = "\(info.backs)"
        v["snaps"] = "\(info.snaps)"
        write(v)
    }

    func cancel(items: Int, duration: Double, info: NodeLogic.Info) {
        var v = base("cancel")
        v["items"] = "\(items)"
        v["duration_s"] = String(format: "%.3f", duration)
        v["open_s"] = info.openS.map { String(format: "%.3f", $0) } ?? ""
        v["backs"] = "\(info.backs)"
        v["snaps"] = "\(info.snaps)"
        write(v)
    }

    /// A click with nothing aimed opened the overview (2026-12-09; same
    /// columns, event "overview").
    func overview(items: Int) {
        var v = base("overview")
        v["items"] = "\(items)"
        write(v)
    }

    /// The Mac reached the picked space (method: ctrlN / server / steps).
    func arrive(method: String, ms: Double?) {
        var v = base(ms == nil ? "no_arrival" : "arrive")
        v["method"] = method
        v["arrive_ms"] = ms.map { String(format: "%.0f", $0) } ?? ""
        write(v)
    }
}
