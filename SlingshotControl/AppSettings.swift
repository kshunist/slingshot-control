import AppKit
import Observation

/// The user's settings (menu bar › Settings…, 2026-12-06), kept in
/// UserDefaults. Drawing and feel only: what a pull picks is judged as the
/// Lab judges it (NodeLogic), except that `sensitivity` scales the finger
/// travel before it reaches the logic.
@MainActor @Observable
final class AppSettings {
    static let shared = AppSettings()

    /// How the arc marks the aimed segment.
    enum Highlight: String, CaseIterable, Identifiable {
        case accent, white
        var id: String { rawValue }
        var title: String {
            switch self {
            case .accent: "System accent colour"
            case .white: "White"
            }
        }
    }

    // defaults
    static let sensitivityDefault = 0.9, hudScaleDefault = 1.0
    static let glassDefault = 0.62, stretchDefault = 30.0

    /// finger travel × this = the pull (higher: less travel for the same aim)
    var sensitivity: Double { didSet { save("sensitivity", sensitivity) } }
    /// the whole HUD's size (arc radius, bands, icons)
    var hudScale: Double { didSet { save("hudScale", hudScale) } }
    /// glass strength of a resting band: lower = clearer (aimed ones are full)
    var glass: Double { didSet { save("glass", glass) } }
    /// how far the aimed segment can stretch outward as the pull goes on, pt
    var stretch: Double { didSet { save("stretch", stretch) } }
    var highlight: Highlight { didSet { save("highlight", highlight.rawValue) } }
    /// the light ticks while aiming and the tick as windows open
    var haptics: Bool { didSet { save("haptics", haptics) } }

    private init() {
        let d = UserDefaults.standard
        func num(_ k: String, _ v: Double) -> Double { d.object(forKey: "set." + k) as? Double ?? v }
        sensitivity = num("sensitivity", Self.sensitivityDefault)
        hudScale = num("hudScale", Self.hudScaleDefault)
        glass = num("glass", Self.glassDefault)
        stretch = num("stretch", Self.stretchDefault)
        highlight = Highlight(rawValue: d.string(forKey: "set.highlight") ?? "") ?? .accent
        haptics = d.object(forKey: "set.haptics") as? Bool ?? true
    }

    private func save(_ k: String, _ v: Any) { UserDefaults.standard.set(v, forKey: "set." + k) }

    func reset() {
        sensitivity = Self.sensitivityDefault
        hudScale = Self.hudScaleDefault
        glass = Self.glassDefault
        stretch = Self.stretchDefault
        highlight = .accent
        haptics = true
    }

    /// The colour of the aimed / picked segment, its window dot and glow.
    var accentColor: NSColor {
        highlight == .accent ? .controlAccentColor : .white
    }
}
