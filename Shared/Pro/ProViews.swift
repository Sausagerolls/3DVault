import SwiftUI

/// What Pro adds, shown on the Pro screen.
struct ProFeature: Identifiable {
    let id: String
    let icon: String
    let title: String
    let detail: String

    static let all: [ProFeature] = [
        ProFeature(id: "themes", icon: "paintpalette.fill", title: "Colour Themes",
                   detail: "Eight accent colours for the app, widgets and Live Activity."),
        ProFeature(id: "icons", icon: "cube.fill", title: "Matching Icons",
                   detail: "A cube app icon and Dock icon in every colour."),
        ProFeature(id: "widget", icon: "square.grid.2x2.fill", title: "All Printers Widget",
                   detail: "Every printer's progress on your Home Screen."),
        ProFeature(id: "menubar", icon: "menubar.rectangle", title: "Menu Bar Monitor",
                   detail: "Print progress in the Mac menu bar, a click away."),
        ProFeature(id: "future", icon: "sparkles", title: "Everything Coming Next",
                   detail: "New Pro features arrive free. No subscription, ever."),
    ]
}

/// The 3DVault cube, drawn in a theme's colours.
struct CubeGlyph: View {
    var theme: AccentTheme = ProSettings.theme
    var size: CGFloat = 80

    var body: some View {
        Canvas { ctx, sz in
            let w = sz.width, h = sz.height
            let cx = w / 2, half = w * 0.42, q = h * 0.25
            let top = CGPoint(x: cx, y: h * 0.02), ul = CGPoint(x: cx - half, y: h * 0.02 + q * 0.96)
            let ur = CGPoint(x: cx + half, y: ul.y), c = CGPoint(x: cx, y: h / 2)
            let ll = CGPoint(x: cx - half, y: h * 0.98 - q * 0.96), lr = CGPoint(x: cx + half, y: ll.y)
            let bottom = CGPoint(x: cx, y: h * 0.98)
            func face(_ pts: [CGPoint], _ color: Color) {
                var p = Path()
                p.addLines(pts)
                p.closeSubpath()
                ctx.fill(p, with: .color(color))
            }
            face([top, ur, c, ul], theme.light)
            face([ul, c, bottom, ll], theme.dark)
            face([c, ur, lr, bottom], theme.color)
        }
        .frame(width: size, height: size)
        .accessibilityHidden(true)
    }
}

struct ProBadge: View {
    var body: some View {
        Text("PRO")
            .font(.caption2.weight(.heavy))
            .padding(.horizontal, 6)
            .padding(.vertical, 2)
            .foregroundStyle(.white)
            .background(ProSettings.theme.color, in: Capsule())
            .accessibilityLabel("Pro")
    }
}

/// The banner at the top of Settings until Pro is bought.
struct ProBanner: View {
    var body: some View {
        HStack(spacing: 14) {
            CubeGlyph(size: 44)
            VStack(alignment: .leading, spacing: 2) {
                Text("3DVault Pro").font(.headline).foregroundStyle(.primary)
                Text("Colour themes, matching icons, the All Printers widget and more. One purchase, forever.")
                    .font(.caption)
                    .foregroundStyle(.secondary)
                    .multilineTextAlignment(.leading)
            }
            Spacer(minLength: 0)
            Image(systemName: "chevron.right").foregroundStyle(.secondary)
        }
        .padding(16)
        .background(
            LinearGradient(colors: [AccentTheme.orange.color.opacity(0.28), AccentTheme.orange.color.opacity(0.08)],
                           startPoint: .topLeading, endPoint: .bottomTrailing),
            in: RoundedRectangle(cornerRadius: 18, style: .continuous))
        .overlay(RoundedRectangle(cornerRadius: 18, style: .continuous).stroke(AccentTheme.orange.color.opacity(0.35)))
        .contentShape(Rectangle())
    }
}

/// The Pro screen: what it adds and the button to buy it.
struct ProPaywall: View {
    @Environment(\.dismiss) private var dismiss
    @State private var store = ProStore.shared

    var body: some View {
        #if os(iOS)
        NavigationStack {
            ZStack {
                RadialGradient(colors: [AccentTheme.orange.color.opacity(0.35), .clear], center: .top, startRadius: 0, endRadius: 420)
                    .ignoresSafeArea()
                ScrollView { content.padding(24).frame(maxWidth: 520).frame(maxWidth: .infinity) }
            }
            .toolbar {
                ToolbarItem(placement: .cancellationAction) {
                    Button { dismiss() } label: { Image(systemName: "xmark") }
                        .accessibilityLabel("Close")
                }
            }
        }
        .onChange(of: store.isPro) { _, v in if v { dismiss() } }
        .task { await store.load() }
        #else
        content
            .padding(30)
            .frame(width: 460)
            .background(RadialGradient(colors: [AccentTheme.orange.color.opacity(0.25), .clear], center: .top, startRadius: 0, endRadius: 360))
            .onChange(of: store.isPro) { _, v in if v { dismiss() } }
            .task { await store.load() }
        #endif
    }

    private var features: [ProFeature] {
        #if os(iOS)
        ProFeature.all.filter { $0.id != "menubar" }
        #else
        ProFeature.all.filter { $0.id != "widget" }
        #endif
    }

    private var content: some View {
        VStack(spacing: 24) {
            VStack(spacing: 10) {
                CubeGlyph(theme: .orange, size: 88)
                Text("3DVault Pro").font(.system(size: 34, weight: .heavy, design: .rounded))
                Text("One purchase. Yours forever.").font(.headline).foregroundStyle(.secondary)
            }
            .padding(.top, 12)

            VStack(alignment: .leading, spacing: 16) {
                ForEach(features) { f in
                    HStack(alignment: .top, spacing: 14) {
                        Image(systemName: f.icon)
                            .font(.title3)
                            .foregroundStyle(AccentTheme.orange.color)
                            .frame(width: 30)
                        VStack(alignment: .leading, spacing: 2) {
                            Text(f.title).font(.headline)
                            Text(f.detail).font(.subheadline).foregroundStyle(.secondary)
                        }
                        Spacer(minLength: 0)
                    }
                }
            }
            .padding(20)
            .background(.regularMaterial, in: RoundedRectangle(cornerRadius: 20, style: .continuous))

            Button {
                Task { await store.purchase() }
            } label: {
                Group {
                    if store.busy {
                        ProgressView()
                    } else {
                        Text(store.price.map { "Unlock for \($0)" } ?? "Unlock 3DVault Pro")
                    }
                }
                .font(.headline)
                .frame(maxWidth: .infinity)
                .padding(.vertical, 6)
            }
            .buttonStyle(.borderedProminent)
            .controlSize(.large)
            .tint(AccentTheme.orange.color)
            .disabled(store.busy)

            HStack {
                Button("Restore Purchase") { Task { await store.restore() } }
                #if os(macOS)
                Spacer()
                Button("Not Now") { dismiss() }.keyboardShortcut(.cancelAction)
                #endif
            }
            .font(.subheadline)
            .buttonStyle(.borderless)
            .disabled(store.busy)

            if let m = store.message {
                Text(m).font(.footnote).foregroundStyle(.secondary).multilineTextAlignment(.center)
            }
            Text("A one-time purchase, shared across your iPhone, iPad and Mac and with Family Sharing. Everything that's free stays free. No subscription.")
                .font(.caption)
                .foregroundStyle(.secondary)
                .multilineTextAlignment(.center)
        }
    }
}

/// A row of colour swatches. Without Pro, only orange can be picked; the others open the Pro screen.
struct ThemePicker: View {
    @Binding var selection: AccentTheme
    let isPro: Bool
    let locked: () -> Void

    var body: some View {
        HStack(spacing: 10) {
            ForEach(AccentTheme.allCases) { t in
                Button {
                    if t == .orange || isPro { selection = t } else { locked() }
                } label: {
                    Circle()
                        .fill(t.color)
                        .frame(width: 26, height: 26)
                        .overlay {
                            if t == (isPro ? selection : .orange) {
                                Image(systemName: "checkmark").font(.caption.bold()).foregroundStyle(.white)
                            } else if !isPro && t != .orange {
                                Image(systemName: "lock.fill").font(.system(size: 9, weight: .bold)).foregroundStyle(.white.opacity(0.85))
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

/// A settings row with a coloured icon tile, and a PRO badge where it needs Pro.
struct SettingsRow: View {
    let icon: String
    let tint: Color
    let title: String
    var pro = false

    var body: some View {
        HStack(spacing: 12) {
            Image(systemName: icon)
                .font(.footnote.weight(.semibold))
                .foregroundStyle(.white)
                .frame(width: 28, height: 28)
                .background(tint.gradient, in: RoundedRectangle(cornerRadius: 7, style: .continuous))
            Text(title).foregroundStyle(.primary)
            if pro { ProBadge() }
            Spacer(minLength: 0)
        }
    }
}

/// The Pro rows of the About section: thanks or Restore, and the debug switch.
struct ProAboutRows: View {
    @State private var store = ProStore.shared

    var body: some View {
        if store.isPro {
            Label("3DVault Pro. Thank you!", systemImage: "checkmark.seal.fill")
                .foregroundStyle(ProSettings.theme.color)
        } else {
            Button("Restore Purchase") { Task { await store.restore() } }
                .disabled(store.busy)
        }
        #if DEBUG
        Toggle("Simulate Pro (Debug)", isOn: $store.simulatePro)
        #endif
        if let m = store.message {
            Text(m).font(.caption).foregroundStyle(.secondary)
        }
    }
}

var appVersion: String {
    let v = Bundle.main.object(forInfoDictionaryKey: "CFBundleShortVersionString") as? String ?? "?"
    let b = Bundle.main.object(forInfoDictionaryKey: "CFBundleVersion") as? String ?? "?"
    return "\(v) (\(b))"
}
