import SwiftUI
import VaultKit

struct SettingsView: View {
    @Environment(AppState.self) private var state
    @Environment(\.dismiss) private var dismiss
    @State private var confirmSignOut = false
    @State private var showPaywall = false
    @State private var pro = ProStore.shared

    var body: some View {
        NavigationStack {
            List {
                if !pro.isPro {
                    Section {
                        Button { showPaywall = true } label: { ProBanner() }
                            .buttonStyle(.plain)
                            .listRowInsets(EdgeInsets())
                            .listRowBackground(Color.clear)
                    }
                }

                Section("Account") {
                    if let user = state.user {
                        HStack(spacing: 12) {
                            Image(systemName: "person.crop.circle.fill")
                                .font(.system(size: 34))
                                .foregroundStyle(.tint)
                            VStack(alignment: .leading, spacing: 1) {
                                Text(user.displayName)
                                Text("\(user.username) · \(state.serverURL?.host() ?? "")").font(.caption).foregroundStyle(.secondary)
                            }
                        }
                        if state.offline {
                            Label("Can't reach the server. Showing offline models.", systemImage: "wifi.slash").foregroundStyle(.orange)
                        }
                        if let url = state.serverURL {
                            Link(destination: url) { SettingsRow(icon: "safari", tint: .blue, title: "Open Web Library") }
                        }
                    }
                }

                Section("Printing") {
                    if state.user?.isAdmin == true, !state.offline {
                        NavigationLink { PrinterSetupView() } label: {
                            SettingsRow(icon: "printer.fill", tint: .orange, title: "Manage Printers")
                        }
                    }
                    NavigationLink { PrintProgressSettings() } label: {
                        SettingsRow(icon: "bell.badge.fill", tint: .red, title: "Print Progress")
                    }
                }

                Section("Personalise") {
                    NavigationLink { AppearanceSettings() } label: {
                        SettingsRow(icon: "paintpalette.fill", tint: .pink, title: "Appearance")
                    }
                    NavigationLink { WidgetSettings() } label: {
                        SettingsRow(icon: "square.grid.2x2.fill", tint: .indigo, title: "Widgets", pro: !pro.isPro)
                    }
                }

                Section("More") {
                    NavigationLink { StorageSettings() } label: {
                        SettingsRow(icon: "internaldrive.fill", tint: .gray, title: "Storage")
                    }
                    NavigationLink { TipsSettings() } label: {
                        SettingsRow(icon: "lightbulb.fill", tint: .yellow, title: "Tips")
                    }
                }

                Section("About") {
                    ProAboutRows()
                    if let s = state.stats {
                        LabeledContent("Models", value: s.models.formatted())
                    }
                    LabeledContent("Version", value: appVersion)
                }

                Section {
                    Button("Sign Out", role: .destructive) { confirmSignOut = true }
                }
            }
            .navigationTitle("Settings")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .confirmationAction) { Button("Done") { dismiss() } }
            }
            .sheet(isPresented: $showPaywall) { ProPaywall() }
            .confirmationDialog("Sign out of 3DVault?", isPresented: $confirmSignOut, titleVisibility: .visible) {
                Button("Sign Out", role: .destructive) {
                    Task {
                        await state.signOut()
                        dismiss()
                    }
                }
            } message: {
                Text("Offline models stay on this device.")
            }
        }
    }
}

private struct PrintProgressSettings: View {
    @AppStorage(PrintTracker.followExternalKey) private var followExternal = true

    var body: some View {
        Form {
            Section {
                Toggle("Follow All Prints", isOn: $followExternal)
            } footer: {
                Text("Show a Live Activity and notifications for prints started on the printer or in another app, as well as prints you send from 3DVault.")
            }
        }
        .navigationTitle("Print Progress")
    }
}

private struct AppearanceSettings: View {
    @AppStorage(Appearance.key) private var appearance = Appearance.system
    @AppStorage(ProSettings.themeKey, store: ProSettings.defaults) private var theme = AccentTheme.orange
    @AppStorage(ProSettings.matchIconKey, store: ProSettings.defaults) private var matchIcon = true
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
                ThemePicker(selection: $theme, isPro: pro.isPro) { showPaywall = true }
                    .padding(.vertical, 4)
            } header: {
                HStack { Text("Accent Colour"); if !pro.isPro { ProBadge() } }
            } footer: {
                Text("Used across the app, its widgets and the Live Activity.")
            }
            Section {
                Toggle(isOn: Binding(get: { matchIcon && pro.isPro }, set: { v in
                    if pro.isPro { matchIcon = v } else { showPaywall = true }
                })) {
                    HStack { Text("Match the App Icon"); if !pro.isPro { ProBadge() } }
                }
            } footer: {
                Text("Changes the cube on your Home Screen to the accent colour.")
            }
        }
        .navigationTitle("Appearance")
        .onChange(of: theme) { pro.applyTheme() }
        .onChange(of: matchIcon) { pro.applyTheme() }
        .sheet(isPresented: $showPaywall) { ProPaywall() }
    }
}

private struct WidgetSettings: View {
    @State private var pro = ProStore.shared
    @State private var showPaywall = false

    var body: some View {
        Form {
            Section {
                Label("Printer", systemImage: "camera.fill")
                Text("A printer's camera and progress. Free.").font(.caption).foregroundStyle(.secondary)
            }
            Section {
                HStack { Label("All Printers", systemImage: "square.grid.2x2.fill"); if !pro.isPro { ProBadge() } }
                Text("Every printer's progress at a glance, in medium and large sizes.").font(.caption).foregroundStyle(.secondary)
                if !pro.isPro {
                    Button("Unlock with 3DVault Pro") { showPaywall = true }
                }
            }
            Section {
                Text("Touch and hold the Home Screen, tap Edit, then Add Widget, and choose 3DVault.")
                    .font(.callout)
            } header: { Text("Adding a Widget") }
        }
        .navigationTitle("Widgets")
        .sheet(isPresented: $showPaywall) { ProPaywall() }
    }
}

private struct StorageSettings: View {
    @Environment(AppState.self) private var state
    @State private var cacheSize = 0

    var body: some View {
        Form {
            Section {
                LabeledContent("Download cache", value: formatBytes(cacheSize))
                LabeledContent("Offline models", value: "\(state.pins.pinned.count)")
                Button("Clear Download Cache") {
                    state.files.clear()
                    state.thumbnails.clearDisk()
                    cacheSize = state.files.size
                }
            } footer: {
                Text("Offline models are kept until you remove them. The cache holds files you've shared and can be cleared any time.")
            }
            if let s = state.stats {
                Section("Library") {
                    LabeledContent("Models", value: s.models.formatted())
                    LabeledContent("Untriaged", value: s.untriaged.formatted())
                }
            }
        }
        .navigationTitle("Storage")
        .onAppear { cacheSize = state.files.size }
    }
}

private struct TipsSettings: View {
    var body: some View {
        Form {
            Section {
                Label("Share files from Safari, Files or Mail with 3DVault to upload them.", systemImage: "square.and.arrow.up")
                Label("Long-press a model in the library for a spinning 3D preview.", systemImage: "cube")
                Label("Add the Printer widget to watch a print from the Home Screen.", systemImage: "square.grid.2x2")
            }
        }
        .navigationTitle("Tips")
    }
}
