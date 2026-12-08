import SwiftUI

/// Settings for 3DVault Pro, kept in the App Group on iOS so the widgets and Live Activity can
/// read them too.
enum ProSettings {
    static let proKey = "pro"
    static let themeKey = "accentTheme"
    static let matchIconKey = "matchAppIcon"
    static let menuBarKey = "menuBarPrints"

    static var defaults: UserDefaults {
        let group = Bundle.main.object(forInfoDictionaryKey: "AppGroup") as? String
        return group.flatMap(UserDefaults.init(suiteName:)) ?? .standard
    }

    /// Whether this Apple Account owns Pro, as last checked by the app.
    static var isPro: Bool { defaults.bool(forKey: proKey) }

    /// The colour in use: the chosen one with Pro, otherwise the standard orange.
    static var theme: AccentTheme {
        guard isPro else { return .orange }
        return defaults.string(forKey: themeKey).flatMap(AccentTheme.init(rawValue:)) ?? .orange
    }
}

/// The app's accent colour. Orange is the standard one; the others come with Pro, each with a
/// matching app icon.
enum AccentTheme: String, CaseIterable, Identifiable {
    case orange, blue, green, teal, purple, pink, red, graphite

    var id: String { rawValue }

    var label: String { rawValue.capitalized }

    /// Red, green and blue, 0 to 1.
    var rgb: (Double, Double, Double) {
        switch self {
        case .orange: (0.94, 0.55, 0.23)
        case .blue: (52 / 255, 120 / 255, 246 / 255)
        case .green: (48 / 255, 180 / 255, 100 / 255)
        case .teal: (40 / 255, 175 / 255, 185 / 255)
        case .purple: (150 / 255, 100 / 255, 240 / 255)
        case .pink: (240 / 255, 90 / 255, 150 / 255)
        case .red: (232 / 255, 72 / 255, 66 / 255)
        case .graphite: (140 / 255, 145 / 255, 155 / 255)
        }
    }

    var color: Color { Color(red: rgb.0, green: rgb.1, blue: rgb.2) }

    /// The cube's lit top and shaded left faces, as in the app icons.
    var light: Color { Color(red: rgb.0 + (1 - rgb.0) * 0.38, green: rgb.1 + (1 - rgb.1) * 0.38, blue: rgb.2 + (1 - rgb.2) * 0.38) }
    var dark: Color { Color(red: rgb.0 * 0.74, green: rgb.1 * 0.74, blue: rgb.2 * 0.74) }

    /// The alternate app icon (iOS) or Dock icon image (Mac); nil for the standard icon.
    var iconName: String? { self == .orange ? nil : "AppIcon-\(label)" }
    var dockIconName: String? { self == .orange ? nil : "DockIcon-\(label)" }
}
