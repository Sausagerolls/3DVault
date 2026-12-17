import SwiftUI
import UniformTypeIdentifiers
import VaultKit

/// Pair printers and change their settings, the same as Settings › Printers in the web app.
/// Only admins get here; the server refuses everyone else as well.
struct PrinterSetupView: View {
    @Environment(AppState.self) private var state
    @State private var machines: [Machine] = []
    @State private var kinds: [MachineKind] = []
    @State private var found: [DiscoveredPrinter]?
    @State private var searching = false
    @State private var slicerAvailable = false
    @State private var importing = false
    @State private var slicerKey: String?
    @State private var editing: MachineDraft?
    @State private var error: String?

    var body: some View {
        Form {
            Section {
                Button {
                    findPrinters()
                } label: {
                    HStack {
                        Label(searching ? "Searching…" : "Find Printers", systemImage: "dot.radiowaves.left.and.right")
                        if searching {
                            Spacer()
                            ProgressView().controlSize(.small)
                        }
                    }
                }
                .disabled(searching)
                Button {
                    editing = MachineDraft(kind: kinds.first?.kind ?? "")
                } label: {
                    Label("Add Printer by Address", systemImage: "plus")
                }
                .disabled(kinds.isEmpty)
                if let found {
                    if found.isEmpty {
                        Text("No printers answered. Check the printer is on the same network. The 3DVault server needs host networking to hear printer announcements; otherwise add the printer by address.")
                            .font(.callout).foregroundStyle(.secondary)
                    }
                    ForEach(found) { p in
                        HStack {
                            VStack(alignment: .leading, spacing: 2) {
                                Text(p.name)
                                Text([p.model, p.host, p.lanMode ? nil : "Not in LAN mode"].compactMap { $0 }.filter { !$0.isEmpty }.joined(separator: " · "))
                                    .font(.caption).foregroundStyle(.secondary)
                            }
                            Spacer()
                            if p.added {
                                Text("Added").foregroundStyle(.secondary)
                            } else {
                                Button("Set Up") { editing = MachineDraft(discovered: p) }
                                    .buttonStyle(.bordered)
                            }
                        }
                    }
                }
            } header: {
                Text("Pair a Printer")
            }

            Section {
                ForEach(machines) { m in
                    Button { editing = MachineDraft(machine: m) } label: {
                        HStack {
                            VStack(alignment: .leading, spacing: 2) {
                                Text(m.name).foregroundStyle(.primary)
                                Text(kinds.first { $0.kind == m.kind }?.label ?? m.kind)
                                    .font(.caption).foregroundStyle(.secondary)
                            }
                            Spacer()
                            if m.enabled {
                                StateBadge(state: m.status.state)
                            } else {
                                Text("Disabled").font(.caption).foregroundStyle(.secondary)
                            }
                            Image(systemName: "chevron.right").font(.caption).foregroundStyle(.tertiary)
                        }
                        .contentShape(Rectangle())
                    }
                    .buttonStyle(.plain)
                }
                if machines.isEmpty {
                    Text("No printers yet.").foregroundStyle(.secondary)
                }
            } header: {
                Text("Connected Printers")
            } footer: {
                Text("Printers 3DVault can send prints to. Everyone signed in can print to them and see their status.")
            }

            Section {
                NavigationLink {
                    SharedPresetsView()
                } label: {
                    Label("Shared Presets", systemImage: "arrow.triangle.2.circlepath")
                }
                if slicerAvailable {
                    Button { importing = true } label: { Label("Import Presets…", systemImage: "square.and.arrow.down") }
                } else {
                    Text("Slicing isn't available in this server's image, so only pre-sliced files can be printed.")
                        .foregroundStyle(.secondary)
                }
            } header: {
                Text("Slicer Presets")
            } footer: {
                if slicerAvailable {
                    Text("Shared presets are the ones the 3DVault plugin shares between your OrcaSlicers; slicing here can use them too. Or import presets exported from OrcaSlicer or Bambu Studio.")
                }
            }

            if !machines.isEmpty, let server = state.client?.baseURL {
                Section {
                    ForEach(machines) { m in
                        LabeledContent(m.name) {
                            Text(server.appending(path: "print-host/\(m.id)").absoluteString)
                                .font(.caption.monospaced()).textSelection(.enabled)
                        }
                    }
                    if let slicerKey {
                        VStack(alignment: .leading, spacing: 4) {
                            Text("API key. Copy it now, as it isn't shown again.").font(.caption).foregroundStyle(.secondary)
                            Text(slicerKey).font(.caption.monospaced()).textSelection(.enabled)
                        }
                    } else {
                        Button("Create API Key") { createKey() }
                    }
                } header: {
                    Text("Send from a Slicer")
                } footer: {
                    Text("OrcaSlicer can send prints to the queue here. In the printer's connection settings choose OctoPrint, then enter the address above and an API key. For a Bambu Lab printer, first turn on “Use 3rd-party print host” in its printer settings.")
                }
            }

            if let error {
                Section { Text(error).foregroundStyle(.red) }
            }
        }
        .formStyle(.grouped)
        .navigationTitle("Manage Printers")
        .inlineTitle()
        .task {
            await load()
            #if DEBUG
            // Testing: VAULT_TEST_SETUP=edit opens the first printer.
            if ProcessInfo.processInfo.environment["VAULT_TEST_SETUP"] == "edit", let m = machines.first {
                try? await Task.sleep(for: .seconds(1))
                editing = MachineDraft(machine: m)
            }
            #endif
        }
        .sheet(item: $editing) { draft in
            NavigationStack {
                MachineEditor(draft: draft, kinds: kinds) { await load() }
            }
            #if os(macOS)
            .frame(minWidth: 480, idealWidth: 520, minHeight: 460, idealHeight: 620, maxHeight: 680)
            #endif
        }
        .fileImporter(isPresented: $importing, allowedContentTypes: [.json, .zip, .data], allowsMultipleSelection: true) { result in
            if case .success(let urls) = result { importPresets(urls) }
        }
    }

    private func load() async {
        guard let client = state.client else { return }
        do {
            async let m = client.machines()
            async let k = client.machineKinds()
            async let s = client.slicerAvailable()
            (machines, kinds, slicerAvailable) = try await (m, k, s)
            error = nil
        } catch is CancellationError {
            return
        } catch let e as URLError where e.code == .cancelled {
            return
        } catch {
            self.error = error.localizedDescription
        }
    }

    private func findPrinters() {
        guard let client = state.client else { return }
        searching = true
        Task {
            defer { searching = false }
            do {
                found = try await client.discoverMachines()
                error = nil
            } catch {
                self.error = error.localizedDescription
            }
        }
    }

    private func createKey() {
        guard let client = state.client else { return }
        Task {
            do {
                slicerKey = try await client.createToken(name: "Slicer")
            } catch {
                self.error = error.localizedDescription
            }
        }
    }

    private func importPresets(_ urls: [URL]) {
        guard let client = state.client else { return }
        Task {
            let scoped = urls.filter { $0.startAccessingSecurityScopedResource() }
            defer { scoped.forEach { $0.stopAccessingSecurityScopedResource() } }
            do {
                let names = try await client.importSlicerPresets(urls)
                state.show("Imported \(names.count) preset\(names.count == 1 ? "" : "s")")
                error = nil
            } catch {
                self.error = error.localizedDescription
            }
        }
    }
}

/// A text field that keeps its label once it has text in it, which a form's own doesn't on iOS.
private struct LabeledField: View {
    let label: String
    @Binding var text: String
    let prompt: String

    var body: some View {
        LabeledContent(label) {
            TextField(label, text: $text, prompt: Text(prompt))
                .labelsHidden()
                .multilineTextAlignment(.trailing)
                .autocorrectionDisabled()
                #if os(iOS)
                .textInputAutocapitalization(.never)
                #endif
        }
    }
}

/// Add a printer or change one. Fields come from the server, as they vary by type of printer.
struct MachineEditor: View {
    @Environment(AppState.self) private var state
    @Environment(\.dismiss) private var dismiss
    @State var draft: MachineDraft
    let kinds: [MachineKind]
    let changed: () async -> Void
    @State private var suggestions: [SlicerPrinterProfile] = []
    @State private var filaments: [SlicerProfile] = []
    @State private var colour = Color.gray
    @State private var saving = false
    @State private var confirmRemove = false
    @State private var error: String?
    @State private var cameras: [CameraConfig] = []
    @State private var cyclers: [PlateCyclerPreset] = []
    @State private var customCycler = false
    @State private var editingCamera: CameraDraft?

    private var kind: MachineKind? { kinds.first { $0.kind == draft.kind } }
    private var printerProfile: String { draft.slicerPrinter.trimmingCharacters(in: .whitespaces) }

    var body: some View {
        Form {
            Section {
                LabeledField(label: "Name", text: $draft.name, prompt: "A1 mini")
                Picker("Type", selection: $draft.kind) {
                    ForEach(kinds) { Text($0.label).tag($0.kind) }
                }
            } footer: {
                if draft.kind == "bambu" {
                    Text("On the printer, turn on LAN Only mode and Developer Mode (Settings › Network on the A1, P1 and X1). The access code is shown on the same screen. Bambu Handy and Bambu cloud stop working with the printer while LAN Only mode is on.")
                }
            }

            if let kind, !kind.fields.isEmpty {
                Section("Connection") {
                    ForEach(kind.fields) { f in
                        if f.secret {
                            LabeledContent(f.label) {
                                SecureField(f.label, text: $draft.secret, prompt: Text(draft.hasSecret ? "Unchanged" : ""))
                                    .labelsHidden()
                                    .multilineTextAlignment(.trailing)
                            }
                        } else {
                            LabeledField(label: f.label, text: f.key == "serial" ? $draft.serial : $draft.host, prompt: "")
                        }
                    }
                }
            }

            Section {
                LabeledField(label: "Slicer profile", text: $draft.slicerPrinter, prompt: "Bambu Lab A1 mini 0.4 nozzle")
                ForEach(suggestions.filter { $0.name != printerProfile }.prefix(8)) { p in
                    Button {
                        draft.slicerPrinter = p.name
                    } label: {
                        VStack(alignment: .leading, spacing: 1) {
                            Text(p.name).foregroundStyle(.primary)
                            Text(p.user ? "Imported" : p.vendor).font(.caption).foregroundStyle(.secondary)
                        }
                        .frame(maxWidth: .infinity, alignment: .leading)
                        .contentShape(Rectangle())
                    }
                    .buttonStyle(.plain)
                }
                if !printerProfile.isEmpty {
                    Picker("Filament in the printer", selection: $draft.installedFilament) {
                        Text("The profile's default").tag("")
                        if !draft.installedFilament.isEmpty, !filaments.contains(where: { $0.name == draft.installedFilament }) {
                            Text(draft.installedFilament).tag(draft.installedFilament)
                        }
                        ForEach(filaments) { f in
                            Text(f.name.components(separatedBy: " @").first ?? f.name).tag(f.name)
                        }
                    }
                    Toggle("Set the filament's colour", isOn: Binding(
                        get: { !draft.installedColour.isEmpty },
                        set: { draft.installedColour = $0 ? colour.hexString : "" }
                    ))
                    if !draft.installedColour.isEmpty {
                        // Bound to the colour itself, not to the saved text. Turning each change into
                        // text and back rounds it, which moved the picker's point as it was dragged.
                        ColorPicker("Colour", selection: $colour, supportsOpacity: false)
                            .onChange(of: colour) { draft.installedColour = colour.hexString }
                    }
                }
            } header: {
                Text("Slicing")
            } footer: {
                Text("The OrcaSlicer printer used when 3DVault slices for this printer. Slicing starts with the filament and colour set here, unless an AMS slot is chosen for the print.")
            }

            Section {
                Picker("Bed size", selection: $draft.printerId) {
                    Text("Unknown").tag(Int?.none)
                    ForEach(state.printers) { Text($0.name).tag(Int?.some($0.id)) }
                }
                Toggle("Enabled", isOn: $draft.enabled)
            }

            Section {
                Toggle("Plate cycler", isOn: Binding(get: { draft.plateCycler }, set: { on in
                    draft.plateCycler = on
                    if on && draft.cyclerGcode.isEmpty { draft.cyclerGcode = cyclers.first?.gcode ?? "" }
                    if on && draft.cyclerPlates == 0 { draft.cyclerPlates = 5 }
                }))
                if draft.plateCycler {
                    let preset = cyclers.first { $0.gcode.trimmingCharacters(in: .whitespacesAndNewlines) == draft.cyclerGcode.trimmingCharacters(in: .whitespacesAndNewlines) }
                    let custom = customCycler || (preset == nil && !draft.cyclerGcode.isEmpty)
                    Picker("Cycler", selection: Binding(get: { custom ? "custom" : preset?.id ?? "" }, set: { id in
                        if let p = cyclers.first(where: { $0.id == id }) {
                            customCycler = false
                            draft.cyclerGcode = p.gcode
                        } else {
                            customCycler = true
                        }
                    })) {
                        ForEach(cyclers) { Text($0.label).tag($0.id) }
                        Text("Custom G-code").tag("custom")
                    }
                    if custom {
                        TextEditor(text: $draft.cyclerGcode)
                            .font(.caption.monospaced())
                            .frame(minHeight: 160)
                            .autocorrectionDisabled()
                            #if os(iOS)
                            .textInputAutocapitalization(.never)
                            #endif
                    }
                    Stepper("Holds \(draft.cyclerPlates) plates", value: $draft.cyclerPlates, in: 1...100)
                    Picker("Let the plate cool first", selection: $draft.cyclerCoolMinutes) {
                        ForEach([0, 1, 2, 3, 5, 10, 15, 20, 30], id: \.self) { Text($0 == 0 ? "No wait" : "\($0) min").tag($0) }
                    }
                }
            } header: {
                Text("Plate Cycler")
            } footer: {
                Text(draft.plateCycler
                     ? "When a print finishes and the next one in the queue is due, 3DVault first sends the printer the moves that swap the plate, whatever started the print. Each swap uses one loaded plate; set how many are loaded on the printer's card. A failed or cancelled print isn't swapped, so someone can check the bed first."
                     : "Swap the plate automatically at the end of each print.")
            }

            Section {
                Toggle("Night mode", isOn: $draft.nightMode)
                if draft.nightMode {
                    DatePicker("From", selection: hhmm($draft.nightStart), displayedComponents: .hourAndMinute)
                    DatePicker("Until", selection: hhmm($draft.nightEnd), displayedComponents: .hourAndMinute)
                }
            } header: {
                Text("Night Mode")
            } footer: {
                Text("Prints run at the slowest speed (Silent) in these hours, then go back to the speed they had. Set a faster speed during the night and that print stays at it. For printers with speed levels, such as Bambu Lab.")
            }

            Section {
                if draft.id == nil {
                    Text("Save the printer to add network cameras to it.").foregroundStyle(.secondary)
                } else {
                    ForEach(cameras) { c in
                        Button { editingCamera = CameraDraft(camera: c) } label: {
                            HStack {
                                Text(c.name).foregroundStyle(.primary)
                                Spacer()
                                Text(c.enabled ? "\(c.fps) fps · \(cameraHeightLabel(c.height))" : "Off")
                                    .font(.caption).foregroundStyle(.secondary)
                                Image(systemName: "chevron.right").font(.caption).foregroundStyle(.tertiary)
                            }
                            .contentShape(Rectangle())
                        }
                        .buttonStyle(.plain)
                    }
                    Button { editingCamera = CameraDraft() } label: { Label("Add Camera", systemImage: "plus") }
                }
            } header: {
                Text("Network Cameras")
            } footer: {
                Text("IP cameras on your network, shown alongside the printer's own camera. Switch between them on the printer's card.")
            }

            if draft.id != nil {
                Section {
                    Button("Remove Printer", role: .destructive) { confirmRemove = true }
                }
            }
        }
        .formStyle(.grouped)
        // An alert, not a line at the end of the form, which is out of sight when Save is pressed.
        .alert("Couldn't Save the Printer", isPresented: Binding(get: { error != nil }, set: { if !$0 { error = nil } })) {
            Button("OK", role: .cancel) { error = nil }
        } message: {
            Text(error ?? "")
        }
        .navigationTitle(draft.id == nil ? "Add Printer" : "Edit Printer")
        .inlineTitle()
        .toolbar {
            ToolbarItem(placement: .cancellationAction) { Button("Cancel") { dismiss() } }
            ToolbarItem(placement: .confirmationAction) {
                Button("Save") { save() }
                    .disabled(saving || draft.name.trimmingCharacters(in: .whitespaces).isEmpty || draft.kind.isEmpty)
            }
        }
        .confirmationDialog("Remove \(draft.name)? Its print history is deleted too.", isPresented: $confirmRemove, titleVisibility: .visible) {
            Button("Remove Printer", role: .destructive) { remove() }
        }
        .onAppear { colour = Color(hex: draft.installedColour) ?? .gray }
        .task { await loadCameras() }
        .task { cyclers = (try? await state.client?.plateCyclers()) ?? [] }
        .navigationDestination(item: $editingCamera) { camera in
            if let machineId = draft.id {
                CameraEditor(draft: camera, machineId: machineId) { await loadCameras() }
            }
        }
        .task(id: printerProfile) {
            // Typing a name looks up matching profiles, a moment after typing stops.
            guard let client = state.client, printerProfile.count >= 2 else {
                suggestions = []
                filaments = []
                return
            }
            try? await Task.sleep(for: .milliseconds(250))
            guard !Task.isCancelled else { return }
            suggestions = (try? await client.slicerPrinters(query: printerProfile)) ?? []
            filaments = (try? await client.slicerFilaments(printer: printerProfile)) ?? []
        }
    }

    private func loadCameras() async {
        guard let client = state.client, let id = draft.id else { return }
        if let list = try? await client.machineCameras(machine: id) { cameras = list }
    }

    private func save() {
        guard let client = state.client else { return }
        saving = true
        Task {
            defer { saving = false }
            do {
                try await client.saveMachine(draft)
                await changed()
                state.changed()
                dismiss()
            } catch {
                self.error = error.localizedDescription
            }
        }
    }

    private func remove() {
        guard let client = state.client, let id = draft.id else { return }
        Task {
            do {
                try await client.deleteMachine(id)
                await changed()
                state.changed()
                dismiss()
            } catch {
                self.error = error.localizedDescription
            }
        }
    }
}

func cameraHeightLabel(_ height: Int) -> String { height == 0 ? "Full size" : "\(height)p" }

/// Add a network camera to a printer or change one, with a test picture before saving.
struct CameraEditor: View {
    @Environment(AppState.self) private var state
    @Environment(\.dismiss) private var dismiss
    @State var draft: CameraDraft
    let machineId: Int
    let changed: () async -> Void
    @State private var preview: PlatformImage?
    @State private var testing = false
    @State private var saving = false
    @State private var confirmRemove = false
    @State private var error: String?
    @State private var devices: [CameraDevice] = []

    private var canSave: Bool {
        !draft.name.trimmingCharacters(in: .whitespaces).isEmpty && !draft.url.trimmingCharacters(in: .whitespaces).isEmpty
    }

    var body: some View {
        Form {
            Section {
                LabeledField(label: "Name", text: $draft.name, prompt: "Side view")
                LabeledField(label: "Address", text: $draft.url, prompt: "rtsp://192.168.1.50/stream1")
                    #if os(iOS)
                    .keyboardType(.URL)
                    #endif
                if !devices.isEmpty {
                    Menu {
                        ForEach(devices) { d in
                            Button("\(d.name) (\(d.path))") { useDevice(d) }
                        }
                    } label: {
                        Label("USB Camera on the Server", systemImage: "web.camera")
                    }
                }
            } footer: {
                Text("An RTSP stream (rtsp://), an MJPEG stream or a JPEG snapshot address (http://). The camera's manual or app lists them. For a USB camera plugged into the server, its device, such as /dev/video0.")
            }

            Section("Sign In") {
                LabeledField(label: "User name", text: $draft.username, prompt: "")
                LabeledContent("Password") {
                    SecureField("Password", text: $draft.password, prompt: Text(draft.hasPassword ? "Unchanged" : ""))
                        .labelsHidden()
                        .multilineTextAlignment(.trailing)
                }
            }

            Section {
                Picker("Frame rate", selection: $draft.fps) {
                    ForEach(CameraDraft.frameRates, id: \.self) { Text("\($0) fps").tag($0) }
                }
                Picker("Resolution", selection: $draft.height) {
                    ForEach(CameraDraft.heights, id: \.self) { Text($0 == 0 ? "As the camera sends it" : "\($0)p").tag($0) }
                }
                Toggle("Show this camera", isOn: $draft.enabled)
            } footer: {
                Text("The server scales the picture down and sends no more than this many frames a second. It can't go above what the camera sends. Lower settings use less data and server power.")
            }

            Section {
                Button {
                    test()
                } label: {
                    HStack {
                        Label(testing ? "Connecting…" : "Test Camera", systemImage: "video")
                        if testing {
                            Spacer()
                            ProgressView().controlSize(.small)
                        }
                    }
                }
                .disabled(testing || draft.url.trimmingCharacters(in: .whitespaces).isEmpty)
                if let preview {
                    Image(platformImage: preview).resizable().aspectRatio(contentMode: .fit)
                        .clipShape(RoundedRectangle(cornerRadius: 8))
                        .frame(maxHeight: 240)
                }
            }

            if let error {
                Section { Text(error).foregroundStyle(.red) }
            }

            if draft.id != nil {
                Section {
                    Button("Remove Camera", role: .destructive) { confirmRemove = true }
                }
            }
        }
        .formStyle(.grouped)
        .navigationTitle(draft.id == nil ? "Add Camera" : "Edit Camera")
        .inlineTitle()
        .toolbar {
            ToolbarItem(placement: .confirmationAction) {
                Button("Save") { save() }.disabled(saving || !canSave)
            }
        }
        .confirmationDialog("Remove the camera \(draft.name)?", isPresented: $confirmRemove, titleVisibility: .visible) {
            Button("Remove Camera", role: .destructive) { remove() }
        }
        .task { devices = (try? await state.client?.cameraDevices()) ?? [] }
    }

    private func useDevice(_ d: CameraDevice) {
        draft.url = d.path
        draft.username = ""
        draft.password = ""
        if draft.name.trimmingCharacters(in: .whitespaces).isEmpty { draft.name = d.name }
    }

    private func test() {
        guard let client = state.client else { return }
        testing = true
        preview = nil
        Task {
            defer { testing = false }
            do {
                let data = try await client.testCamera(draft)
                preview = PlatformImage(data: data)
                error = nil
            } catch {
                self.error = error.localizedDescription
            }
        }
    }

    private func save() {
        guard let client = state.client else { return }
        saving = true
        Task {
            defer { saving = false }
            do {
                try await client.saveCamera(draft, machine: machineId)
                await changed()
                state.changed()
                dismiss()
            } catch {
                self.error = error.localizedDescription
            }
        }
    }

    private func remove() {
        guard let client = state.client, let id = draft.id else { return }
        Task {
            do {
                try await client.deleteCamera(id)
                await changed()
                state.changed()
                dismiss()
            } catch {
                self.error = error.localizedDescription
            }
        }
    }
}

/// An "HH:MM" string as a time of day today, for a DatePicker.
private func hhmm(_ text: Binding<String>) -> Binding<Date> {
    Binding(
        get: {
            let parts = text.wrappedValue.split(separator: ":").compactMap { Int($0) }
            let h = parts.first ?? 0, m = parts.count > 1 ? parts[1] : 0
            return Calendar.current.date(bySettingHour: h, minute: m, second: 0, of: .now) ?? .now
        },
        set: { date in
            let c = Calendar.current.dateComponents([.hour, .minute], from: date)
            text.wrappedValue = String(format: "%02d:%02d", c.hour ?? 0, c.minute ?? 0)
        }
    )
}


/// Presets the OrcaSlicer plugin shares between OrcaSlicers. Server slicing can use them too.
struct SharedPresetsView: View {
    @Environment(AppState.self) private var state
    @State private var presets: [SharedPreset] = []
    @State private var loaded = false
    @State private var error: String?
    @State private var removing: SharedPreset?

    private static let kinds = [("machine", "Printers"), ("process", "Processes"), ("filament", "Filaments")]

    var body: some View {
        Form {
            let live = presets.filter { !$0.deleted }
            if loaded && live.isEmpty {
                Section {
                    Text("None yet. Install the 3DVault plugin in OrcaSlicer and press Share Now on its tab.")
                        .foregroundStyle(.secondary)
                }
            }
            ForEach(Self.kinds, id: \.0) { kind, title in
                let rows = live.filter { $0.kind == kind }
                if !rows.isEmpty {
                    Section(title) {
                        ForEach(rows) { p in
                            NavigationLink {
                                SharedPresetDetail(preset: p)
                            } label: {
                                VStack(alignment: .leading, spacing: 2) {
                                    Text(p.name)
                                    Text([p.inherits.map { "Based on \($0)" }, "\(p.updatedBy), \(p.updated.formatted(date: .abbreviated, time: .shortened))"]
                                        .compactMap { $0 }.filter { !$0.isEmpty }.joined(separator: " · "))
                                        .font(.caption).foregroundStyle(.secondary)
                                }
                            }
                            .contextMenu {
                                Button(role: .destructive) { removing = p } label: { Label("Remove", systemImage: "trash") }
                            }
                            .swipeActions {
                                Button(role: .destructive) { removing = p } label: { Label("Remove", systemImage: "trash") }
                            }
                        }
                    }
                }
            }
            Section {
            } footer: {
                Text("Your OrcaSlicer presets, shared between OrcaSlicers by the 3DVault plugin. Slicing in 3DVault can use them too: they're listed with the built-in printers, processes and filaments.")
            }
        }
        .formStyle(.grouped)
        .navigationTitle("Shared Presets")
        .overlay { if !loaded { ProgressView() } }
        .task { await load() }
        .refreshable { await load() }
        .confirmationDialog("Remove \(removing?.name ?? "")?", isPresented: Binding(get: { removing != nil }, set: { if !$0 { removing = nil } }), titleVisibility: .visible) {
            Button("Remove Preset", role: .destructive) { if let p = removing { remove(p) } }
        } message: {
            Text("It's also removed from every OrcaSlicer that shares presets, at its next share. Each keeps a copy in the plugin's folder.")
        }
        .alert("Couldn't Load Shared Presets", isPresented: Binding(get: { error != nil }, set: { if !$0 { error = nil } })) {
            Button("OK", role: .cancel) { error = nil }
        } message: {
            Text(error ?? "")
        }
    }

    private func load() async {
        guard let client = state.client else { return }
        do {
            presets = try await client.sharedPresets()
        } catch {
            self.error = error.localizedDescription
        }
        loaded = true
    }

    private func remove(_ p: SharedPreset) {
        guard let client = state.client else { return }
        Task {
            do {
                try await client.deleteSharedPreset(p)
                await load()
            } catch {
                self.error = error.localizedDescription
            }
        }
    }
}

/// The settings a shared preset changes from the preset it's based on.
struct SharedPresetDetail: View {
    @Environment(AppState.self) private var state
    let preset: SharedPreset
    @State private var settings: [(String, String)]?
    @State private var error: String?

    var body: some View {
        Form {
            if let error {
                Text(error).foregroundStyle(.red)
            } else if let settings {
                Section {
                    ForEach(settings, id: \.0) { key, value in
                        LabeledContent(key) {
                            Text(value).textSelection(.enabled).multilineTextAlignment(.trailing)
                        }
                        .font(.callout)
                    }
                } footer: {
                    Text(preset.inherits.map { "Everything else comes from \($0)." } ?? "")
                }
            } else {
                ProgressView()
            }
        }
        .formStyle(.grouped)
        .navigationTitle(preset.name)
        .inlineTitle()
        .task {
            guard let client = state.client else { return }
            do {
                let content = try await client.sharedPresetSettings(preset)
                settings = content
                    .filter { $0.key != "printhost_apikey" }
                    .map { ($0.key, Self.text($0.value)) }
                    .sorted { $0.0 < $1.0 }
            } catch {
                self.error = error.localizedDescription
            }
        }
    }

    private static func text(_ v: JSONValue) -> String {
        switch v {
        case .string(let s): s
        case .array(let a): a.map(text).joined(separator: ", ")
        case .null: ""
        default: v.description
        }
    }
}
