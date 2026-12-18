import Foundation

/// Lab v3.1's values (Resources/params.json, written by tools/export_params.py
/// from 03_lab/slingshot_lab_v3.py), so the Lab stays the one place to tune.
/// Names follow the Lab's constants.
struct Params: Decodable, Sendable {
    enum OpenMode: String, Decodable, Sendable {
        case click, thumb, dwell, pull, both, none
    }

    var version: String          // the Lab's VERSION for these values
    var variant: String
    // NodeLogic
    var deadZone: Double         // min pull length (pad widths) to aim
    var deadHysteresis: Double   // extra pull an aimed item keeps
    var angleHysteresis: Double  // degrees an aimed segment keeps (half each side)
    var smoothing: Double        // weight of the newest centroid, layer 1
    var smoothingL2: Double      // ... in layer 2 (steadier)
    var releaseLookback: Double  // s; judge a release by the pull this long before
    var padAspect: Double        // trackpad width / height
    var arcSpan: Double          // degrees of the layer-1 arc, centred on up
    var arcReach: Double         // degrees past the ends the aim still picks
    var edgeHold: Double         // extra degrees a held aim keeps there
    var arcFocus: Double         // the aimed segment this much longer
    var layoutReach: Double?     // v3.1: 0 = the layout stays inside the rest arc; nil = v3
    var neighborPad: Double      // degrees the opened desktop's neighbours grow
    var sliceAngle: Double       // degrees of aim per window once open
    var sliceHold: Double        // a lit slice holds this much of a slice (layer 1)
    var sliceEdge: Double        // on opening the aim sits this far inside its slice
    var rowHold: Double          // an aimed window holds this much of a slice (layer 2)
    var arcBack: Double          // degrees past the window arc's ends = back to layer 1
    var arcAnchor: Double        // the window arc's place between the desktop and the aim
    var childMax: Int            // windows a desktop shows
    var openMode: OpenMode       // layer 2 opens on (v3.1: click)
    var openPull: Double         // pull length that opens (pull / both)
    var dwell: Double            // s resting that opens (dwell / both)
    var dwellSpeed: Double       // pad widths / s: slower than this = resting
    var thumbGrace: Double       // s: fingers landing this soon still aim (thumb)
    // feedback
    var maxPull: Double
    var hudTime: Double
    var hudDim: Double
    var hapticQuiet: Double
    var clickQuiet: Double
    // the HUD's drawing (Lab, LOOK "icons"): px unless noted
    var arcRing: Double          // desktop arc radius, share of R
    var arcGap: Double           // degrees between two segments
    var arcWidth: Double
    var arcWidthOn: Double       // the aimed / picked segment
    var arcCorner: Double
    var arc2Gap: Double          // desktop arc -> window arc
    var arc2Width: Double
    var iconSize: Double
    var iconSizeOn: Double
    var iconCorner: Double
    var iconArcExtra: Double     // icons look: segments this much thicker
    var iconRingScale: Double    // icons look: the desktop arc this much larger
    var cursorScale: Double      // icons look: aim ring and hand dot larger
    var windowDot: Double        // radius of a window's dot
    var aimReach: Double         // pull (pad widths) at which the drawn aim reaches the arc
    var arcMagnet: Double        // drawn aim turns this share toward what it picks
    var sliceMagnet: Bool        // ... toward the lit window slice (layer 1)
    var aimGlide: Double         // s; the drawn aim's glide on opening
    var focusTime: Double        // s; segments ease to their layout

    enum CodingKeys: String, CodingKey {
        case version = "VERSION", variant = "VARIANT"
        case deadZone = "DEAD_ZONE", deadHysteresis = "DEAD_HYSTERESIS"
        case angleHysteresis = "ANGLE_HYSTERESIS", smoothing = "SMOOTHING"
        case smoothingL2 = "SMOOTHING_L2", releaseLookback = "RELEASE_LOOKBACK"
        case padAspect = "PAD_ASPECT", arcSpan = "ARC_SPAN", arcReach = "ARC_REACH"
        case edgeHold = "EDGE_HOLD", arcFocus = "ARC_FOCUS"
        case layoutReach = "LAYOUT_REACH", neighborPad = "NEIGHBOR_PAD"
        case sliceAngle = "SLICE_ANGLE", sliceHold = "SLICE_HOLD"
        case sliceEdge = "SLICE_EDGE", rowHold = "ROW_HOLD", arcBack = "ARC_BACK"
        case arcAnchor = "ARC_ANCHOR", childMax = "CHILD_MAX", openMode = "OPEN_MODE"
        case openPull = "OPEN_PULL", dwell = "DWELL", dwellSpeed = "DWELL_SPEED"
        case thumbGrace = "THUMB_GRACE", maxPull = "MAX_PULL", hudTime = "HUD_TIME"
        case hudDim = "HUD_DIM", hapticQuiet = "HAPTIC_QUIET", clickQuiet = "CLICK_QUIET"
        case arcRing = "ARC_RING", arcGap = "ARC_GAP", arcWidth = "ARC_WIDTH"
        case arcWidthOn = "ARC_WIDTH_ON", arcCorner = "ARC_CORNER", arc2Gap = "ARC2_GAP"
        case arc2Width = "ARC2_WIDTH", iconSize = "ICON_SIZE", iconSizeOn = "ICON_SIZE_ON"
        case iconCorner = "ICON_CORNER", iconArcExtra = "ICON_ARC_EXTRA"
        case iconRingScale = "ICON_RING_SCALE", cursorScale = "CURSOR_SCALE"
        case windowDot = "WINDOW_DOT", aimReach = "AIM_REACH", arcMagnet = "ARC_MAGNET"
        case sliceMagnet = "SLICE_MAGNET", aimGlide = "AIM_GLIDE", focusTime = "FOCUS_TIME"
    }

    static func load(_ url: URL) throws -> Params {
        try JSONDecoder().decode(Params.self, from: Data(contentsOf: url))
    }

    /// params.json in the app bundle.
    static func bundled() throws -> Params {
        guard let url = Bundle.main.url(forResource: "params", withExtension: "json")
        else { throw CocoaError(.fileNoSuchFile) }
        return try load(url)
    }
}
