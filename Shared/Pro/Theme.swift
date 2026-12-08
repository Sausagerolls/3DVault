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

    var color: Color {
        switch self {
        case .orange: Color(red: 0.94, green: 0.55, blue: 0.23)
        case .blue: Color(red: 52 / 255, green: 120 / 255, blue: 246 / 255)
        case .green: Color(red: 48 / 255, green: 180 / 255, blue: 100 / 255)
        case .teal: Color(red: 40 / 255, green: 175 / 255, blue: 185 / 255)
        case .purple: Color(red: 150 / 255, green: 100 / 255, blue: 240 / 255)
        case .pink: Color(red: 240 / 255, green: 90 / 255, blue: 150 / 255)
        case .red: Color(red: 232 / 255, green: 72 / 255, blue: 66 / 255)
        case .graphite: Color(red: 140 / 255, green: 145 / 255, blue: 155 / 255)
        }
    }

    /// The alternate app icon (iOS) or Dock icon image (Mac); nil for the standard icon.
    var iconName: String? { self == .orange ? nil : "AppIcon-\(label)" }
    var dockIconName: String? { self == .orange ? nil : "DockIcon-\(label)" }
}
