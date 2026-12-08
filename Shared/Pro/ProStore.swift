import StoreKit
import SwiftUI
#if canImport(WidgetKit)
import WidgetKit
#endif

/// 3DVault Pro: a one-time purchase, shared by the iPhone, iPad and Mac apps, that adds colour
/// themes with matching icons, the All Printers widget and the Mac menu bar print monitor.
/// Everything else in the app stays free.
@MainActor @Observable
final class ProStore {
    static let shared = ProStore()
    static let productID = "com.3dvault.mac.pro"

    private(set) var product: Product?
    private(set) var isPro = ProSettings.isPro
    private(set) var busy = false
    var message: String?
    private var updates: Task<Void, Never>?

    private init() {
        // Purchases made on another device, Ask to Buy approvals and refunds arrive here.
        updates = Task { [weak self] in
            for await result in Transaction.updates {
                if case .verified(let t) = result { await t.finish() }
                await self?.refresh()
            }
        }
        Task { await load() }
    }

    var price: String? { product?.displayPrice }

    func load() async {
        if product == nil { product = try? await Product.products(for: [Self.productID]).first }
        await refresh()
    }

    func refresh() async {
        var owned = false
        for await result in Transaction.currentEntitlements {
            if case .verified(let t) = result, t.productID == Self.productID, t.revocationDate == nil { owned = true }
        }
        set(owned)
    }

    func purchase() async {
        if product == nil { await load() }
        guard let product else {
            message = "Couldn't reach the App Store. Try again later."
            return
        }
        busy = true
        defer { busy = false }
        do {
            switch try await product.purchase() {
            case .success(let result):
                guard case .verified(let t) = result else {
                    message = "The App Store couldn't confirm the purchase."
                    return
                }
                await t.finish()
                set(true)
            case .pending:
                message = "The purchase is waiting for approval."
            case .userCancelled:
                break
            @unknown default:
                break
            }
        } catch {
            message = error.localizedDescription
        }
    }

    func restore() async {
        busy = true
        defer { busy = false }
        do {
            try await AppStore.sync()
        } catch StoreKitError.userCancelled {
            return
        } catch {
            message = error.localizedDescription
            return
        }
        await refresh()
        if !isPro { message = "No 3DVault Pro purchase was found for this Apple Account." }
    }

    private func set(_ owned: Bool) {
        let changed = owned != ProSettings.isPro
        isPro = owned
        ProSettings.defaults.set(owned, forKey: ProSettings.proKey)
        if changed { applyTheme() }
    }

    /// Puts the app icon (or Dock icon) and widgets in step with the chosen colour.
    func applyTheme() {
        let theme = ProSettings.theme
        #if os(iOS)
        let match = ProSettings.defaults.object(forKey: ProSettings.matchIconKey) as? Bool ?? true
        let icon = match ? theme.iconName : nil
        if UIApplication.shared.supportsAlternateIcons, UIApplication.shared.alternateIconName != icon {
            UIApplication.shared.setAlternateIconName(icon)
        }
        WidgetCenter.shared.reloadAllTimelines()
        #elseif os(macOS)
        let match = ProSettings.defaults.object(forKey: ProSettings.matchIconKey) as? Bool ?? true
        NSApp.applicationIconImage = (match ? theme.dockIconName : nil).flatMap { NSImage(named: $0) }
        #endif
    }
}

/// The Pro section of Settings: what it includes and how to buy it, or its options once bought.
struct ProSection: View {
    @State private var store = ProStore.shared
    @AppStorage(ProSettings.themeKey, store: ProSettings.defaults) private var theme = AccentTheme.orange
    @AppStorage(ProSettings.matchIconKey, store: ProSettings.defaults) private var matchIcon = true
    @AppStorage(ProSettings.menuBarKey, store: ProSettings.defaults) private var menuBar = true

    var body: some View {
        Section {
            if store.isPro {
                Label("Thanks for supporting 3DVault", systemImage: "heart.fill")
                    .foregroundStyle(theme.color)
                ThemePicker(selection: $theme)
                Toggle(appIconLabel, isOn: $matchIcon)
                #if os(macOS)
                Toggle("Show prints in the menu bar", isOn: $menuBar)
                #endif
            } else {
                VStack(alignment: .leading, spacing: 6) {
                    Text("A one-time purchase that supports development. Everything you use now stays free.")
                    feature("paintpalette", "Colour themes, with matching \(appIconWord)s")
                    #if os(iOS)
                    feature("square.grid.2x2", "All Printers widget for the Home Screen")
                    #else
                    feature("menubar.rectangle", "Print progress in the menu bar")
                    #endif
                    feature("iphone.and.arrow.forward", "One purchase for iPhone, iPad and Mac")
                }
                .font(.callout)
                Button {
                    Task { await store.purchase() }
                } label: {
                    Text(store.price.map { "Get 3DVault Pro for \($0)" } ?? "Get 3DVault Pro")
                }
                .disabled(store.busy)
                Button("Restore Purchase") { Task { await store.restore() } }
                    .disabled(store.busy)
            }
            if let m = store.message {
                Text(m).font(.caption).foregroundStyle(.secondary)
            }
        } header: {
            Text("3DVault Pro")
        }
        .onChange(of: theme) { store.applyTheme() }
        .onChange(of: matchIcon) { store.applyTheme() }
        .task { await store.load() }
    }

    private var appIconWord: String {
        #if os(iOS)
        "app icon"
        #else
        "Dock icon"
        #endif
    }

    private var appIconLabel: String { "Match the \(appIconWord)" }

    private func feature(_ symbol: String, _ text: String) -> some View {
        Label(text, systemImage: symbol).foregroundStyle(.secondary)
    }
}

/// A row of colour swatches.
struct ThemePicker: View {
    @Binding var selection: AccentTheme

    var body: some View {
        LabeledContent("Colour") {
            HStack(spacing: 8) {
                ForEach(AccentTheme.allCases) { t in
                    Button {
                        selection = t
                    } label: {
                        Circle()
                            .fill(t.color)
                            .frame(width: 22, height: 22)
                            .overlay {
                                if t == selection {
                                    Image(systemName: "checkmark").font(.caption2.bold()).foregroundStyle(.white)
                                }
                            }
                    }
                    .buttonStyle(.plain)
                    .accessibilityLabel(t.label)
                    .accessibilityAddTraits(t == selection ? .isSelected : [])
                }
            }
        }
    }
}

extension View {
    /// The app's accent colour: the Pro theme when one is chosen.
    func proTint() -> some View { modifier(ProTint()) }
}

private struct ProTint: ViewModifier {
    @State private var store = ProStore.shared
    @AppStorage(ProSettings.themeKey, store: ProSettings.defaults) private var theme = AccentTheme.orange

    func body(content: Content) -> some View {
        content.tint(store.isPro ? theme.color : AccentTheme.orange.color)
    }
}
