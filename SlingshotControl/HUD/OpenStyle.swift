import Foundation

/// How the windows of the aimed desktop open (layer 2), chosen in the menu
/// bar (2026-12-03). Suggested by re-evaluation participants (R1,
/// R2): the four-finger click of v3.1 takes effort.
///
/// - click: v3.1 as in the Lab re-evaluation - press the trackpad while aiming
/// - band: pull on past a rubber band. From `bandStart` the drawn pull gives
///   only `bandGive` of the hand's travel (it resists); at `bandOpen` it
///   gives way and the windows open (NodeLogic's pull opening, OPEN_PULL set
///   to bandOpen), with a firm tick. Lifting one finger (the other three
///   staying down) cancels: an easy way out of a long pull (user, 2026-12-03)
/// - lift: lift one of the four fingers (the little finger is easiest) and
///   keep the other three down for `liftConfirm`: the windows open and the
///   three aim on. Lifting more (or the fingers one after another faster
///   than that) still releases. NodeLogic's press opening, as the click.
///   2026-12-03 (R2, F8-F9): the finger count is the layer - three fingers
///   stay on that desktop's windows (no slipping onto a neighbour), putting
///   the fourth finger back returns to the desktops
enum OpenStyle: String, CaseIterable, Identifiable, Sendable {
    case click, band, lift

    var id: String { rawValue }

    var title: String {
        switch self {
        case .click: "Click while aiming"
        case .band: "Pull past the rubber band"
        case .lift: "Lift one finger"
        }
    }

    /// NodeLogic's opening for this style.
    var logicMode: Params.OpenMode { self == .band ? .pull : .click }

    // hand test 2026-12-03: 0.12 / 0.20 "too far to pull" -> shorter
    static let bandStart = 0.09     // pull (pad widths) where the band starts to resist
    static let bandOpen = 0.15      // ... and where it gives way: the windows open
    static let bandGive = 0.35      // drawn travel per hand travel past bandStart
    static let liftConfirm = 0.07   // s: one finger up, the other three still down
    /// F11 (R2, 2026-12-03): coming back this share of the longest pull
    /// cancels, in every style (NodeLogic.cancelReturn)
    static let cancelReturn = 0.5

    static let key = "openStyle"
    static var saved: OpenStyle {
        UserDefaults.standard.string(forKey: key).flatMap(OpenStyle.init) ?? .click
    }
}
