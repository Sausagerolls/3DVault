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
    /// Pro is owned (or, in debug builds, simulated).
    private(set) var isPro = ProSettings.isPro
    /// What the App Store says, before any simulation.
    @ObservationIgnored private var owned = ProSettings.defaults.bool(forKey: "proOwned")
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
        #if DEBUG
        isPro = owned || simulatePro
        #endif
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

    #if DEBUG
    /// Debug builds only: turn Pro on without buying it, to try the Pro features.
    var simulatePro: Bool = ProSettings.defaults.bool(forKey: "proSimulate") {
        didSet {
            ProSettings.defaults.set(simulatePro, forKey: "proSimulate")
            set(owned)
        }
    }
    #endif

    private func set(_ owned: Bool) {
        self.owned = owned
        ProSettings.defaults.set(owned, forKey: "proOwned")
        var effective = owned
        #if DEBUG
        effective = effective || simulatePro
        #endif
        let changed = effective != ProSettings.isPro
        isPro = effective
        // Widgets and the Live Activity read this.
        ProSettings.defaults.set(effective, forKey: ProSettings.proKey)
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
