import SwiftUI
import VaultKit

/// Settings in tabs: everyday ones first, look and feel next, Pro last.
struct SettingsView: View {
    /// Which tab is open (set before opening Settings to jump to one).
    @AppStorage("mac.settingsTab") private var tab = "general"

    var body: some View {
        TabView(selection: $tab) {
            GeneralPane().tabItem { Label("General", systemImage: "gearshape") }.tag("general")
            SlicerPane().tabItem { Label("Slicer", systemImage: "square.stack.3d.up") }.tag("slicer")
            InboxPane().tabItem { Label("Inbox", systemImage: "tray.and.arrow.down") }.tag("inbox")
            StoragePane().tabItem { Label("Storage", systemImage: "internaldrive") }.tag("storage")
            AppearancePane().tabItem { Label("Appearance", systemImage: "paintpalette") }.tag("appearance")
            ProPane().tabItem { Label("Pro", systemImage: "star.circle") }.tag("pro")
        }
        .frame(width: 560)
        .scenePadding()
    }
}

private struct GeneralPane: View {
    @Environment(AppState.self) private var state
    @State private var showPrinters = false
    @State private var showPaywall = false
    @State private var pro = ProStore.shared

    var body: some View {
        Form {
            if !pro.isPro {
                Section {
                    Button { showPaywall = true } label: { ProBanner() }
                        .buttonStyle(.plain)
                }
            }
            Section("Account") {
                if let user = state.user {
                    LabeledContent("Signed in as", value: "\(user.displayName) (\(user.username))")
                    LabeledContent("Server", value: state.serverURL?.absoluteString ?? "")
                    HStack {
                        if let url = state.serverURL {
                            Link("Open Web Library", destination: url)
                        }
                        Spacer()
                        Button("Sign Out…") { Task { await state.signOut() } }
                    }
                } else {
                    Text("Not signed in").foregroundStyle(.secondary)
                }
            }
            if state.user?.isAdmin == true, !state.offline {
                Section("Printers") {
                    LabeledContent("Printers, cameras and plate cycling") {
                        Button("Manage Printers…") { showPrinters = true }
                    }
                }
            }
            Section("About") {
                ProAboutRows()
                LabeledContent("Version", value: appVersion)
            }
        }
        .formStyle(.grouped)
        .frame(height: 460)
        .sheet(isPresented: $showPaywall) { ProPaywall() }
        .sheet(isPresented: $showPrinters) {
            NavigationStack {
                PrinterSetupView()
                    .toolbar {
                        ToolbarItem(placement: .confirmationAction) { Button("Done") { showPrinters = false } }
                    }
            }
            .frame(width: 520, height: 560)
        }
    }
}

private struct SlicerPane: View {
    @AppStorage(Slicer.preferenceKey) private var preferredSlicer = ""

    var body: some View {
        Form {
            Section {
                // Shows the slicer in use, which is the first one found until one is chosen.
                Picker("Open models in", selection: Binding(get: { Slicer.preferred?.id ?? preferredSlicer }, set: { preferredSlicer = $0 })) {
                    ForEach(Slicer.installed) { Text($0.name).tag($0.id) }
                    if Slicer.installed.isEmpty { Text("No slicers found").tag("") }
                }
            } footer: {
                Text("Double-click a model to open it. Slicer projects (3MF with settings) open as-is; otherwise every mesh opens together.")
                    .foregroundStyle(.secondary)
            }
        }
        .formStyle(.grouped)
        .frame(height: 200)
    }
}

private struct InboxPane: View {
    @Environment(AppState.self) private var state
    @State private var inboxEnabled = InboxWatcher.enabled && InboxWatcher.folder != nil
    @State private var inboxFolder = InboxWatcher.folder

    var body: some View {
        Form {
            Section {
                Toggle("Upload anything saved to the Inbox folder", isOn: $inboxEnabled)
                    .disabled(inboxFolder == nil)
                    .onChange(of: inboxEnabled) { _, on in
                        InboxWatcher.enabled = on
                        if on { state.inbox.start() } else { state.inbox.stop() }
                    }
                LabeledContent("Folder", value: inboxFolder?.path(percentEncoded: false) ?? "None chosen")
                HStack {
                    Button(inboxFolder == nil ? "Choose Folder…" : "Change Folder…") {
                        guard InboxWatcher.chooseFolder() else { return }
                        inboxFolder = InboxWatcher.folder
                        inboxEnabled = true
                        InboxWatcher.enabled = true
                        state.inbox.start()
                    }
                    if let inboxFolder {
                        Button("Show in Finder") { NSWorkspace.shared.open(inboxFolder) }
                    }
                    if let last = state.inbox.lastImport { Text(last).font(.caption).foregroundStyle(.secondary) }
                }
            } footer: {
                Text("Uploaded items move to Imported inside the folder. Files already in the library are skipped.")
                    .foregroundStyle(.secondary)
            }
        }
        .formStyle(.grouped)
        .frame(height: 260)
    }
}

private struct StoragePane: View {
    @Environment(AppState.self) private var state
    @State private var cacheSize = 0

    var body: some View {
        Form {
            Section {
                LabeledContent("Download cache", value: formatBytes(cacheSize))
                LabeledContent("Kept on this Mac", value: "\(state.pins.pinned.count) models")
                HStack {
                    Button("Clear Cache") {
                        state.files.clear()
                        state.thumbnails.clearDisk()
                        cacheSize = state.files.size
                    }
                    Button("Show Pinned in Finder") { NSWorkspace.shared.open(PinStore.root) }
                }
            }
        }
        .formStyle(.grouped)
        .frame(height: 200)
        .onAppear { cacheSize = state.files.size }
    }
}

private struct AppearancePane: View {
    @AppStorage(Appearance.key) private var appearance = Appearance.system
    @AppStorage(ProSettings.themeKey, store: ProSettings.defaults) private var theme = AccentTheme.orange
    @AppStorage(ProSettings.matchIconKey, store: ProSettings.defaults) private var matchIcon = true
    @AppStorage(ProSettings.menuBarKey, store: ProSettings.defaults) private var menuBar = true
    @State private var pro = ProStore.shared
    @State private var showPaywall = false

    var body: some View {
        Form {
            Section {
                Picker("Appearance", selection: $appearance) {
                    ForEach(Appearance.allCases) { Text($0.label).tag($0) }
                }
                .pickerStyle(.segmented)
            }
            Section {
                LabeledContent {
                    ThemePicker(selection: $theme, isPro: pro.isPro) { showPaywall = true }
                } label: {
                    HStack { Text("Accent colour"); if !pro.isPro { ProBadge() } }
                }
                Toggle(isOn: gated($matchIcon)) {
                    HStack { Text("Match the Dock icon"); if !pro.isPro { ProBadge() } }
                }
            } footer: {
                Text("The Dock icon changes while 3DVault is open.").foregroundStyle(.secondary)
            }
            Section {
                Toggle(isOn: gated($menuBar)) {
                    HStack { Text("Show prints in the menu bar"); if !pro.isPro { ProBadge() } }
                }
            } footer: {
                Text("The print finishing soonest, and every printer's progress a click away.").foregroundStyle(.secondary)
            }
        }
        .formStyle(.grouped)
        .frame(height: 380)
        .onChange(of: theme) { pro.applyTheme() }
        .onChange(of: matchIcon) { pro.applyTheme() }
        .sheet(isPresented: $showPaywall) { ProPaywall() }
    }

    /// Off without Pro; switching it on opens the Pro screen instead.
    private func gated(_ b: Binding<Bool>) -> Binding<Bool> {
        Binding(get: { b.wrappedValue && pro.isPro }, set: { v in
            if pro.isPro { b.wrappedValue = v } else { showPaywall = true }
        })
    }
}

private struct ProPane: View {
    @State private var pro = ProStore.shared
    @State private var showPaywall = false

    var body: some View {
        Form {
            Section {
                HStack(spacing: 16) {
                    CubeGlyph(size: 56)
                    VStack(alignment: .leading, spacing: 3) {
                        Text("3DVault Pro").font(.title2.bold())
                        Text(pro.isPro ? "Unlocked. Thank you for supporting 3DVault!" : "One purchase. Yours forever.")
                            .foregroundStyle(.secondary)
                    }
                }
                .padding(.vertical, 4)
                if !pro.isPro {
                    HStack {
                        Button("Unlock 3DVault Pro…") { showPaywall = true }
                            .buttonStyle(.borderedProminent)
                        Button("Restore Purchase") { Task { await pro.restore() } }
                            .disabled(pro.busy)
                    }
                }
            }
            Section("Included") {
                ForEach(ProFeature.all.filter { $0.id != "widget" }) { f in
                    Label {
                        VStack(alignment: .leading, spacing: 1) {
                            Text(f.title)
                            Text(f.detail).font(.caption).foregroundStyle(.secondary)
                        }
                    } icon: {
                        Image(systemName: f.icon).foregroundStyle(ProSettings.theme.color)
                    }
                }
            }
            #if DEBUG
            Section("Debug") {
                Toggle("Simulate Pro (Debug)", isOn: $pro.simulatePro)
            }
            #endif
            if let m = pro.message {
                Text(m).font(.caption).foregroundStyle(.secondary)
            }
        }
        .formStyle(.grouped)
        .frame(height: 460)
        .sheet(isPresented: $showPaywall) { ProPaywall() }
    }
}
