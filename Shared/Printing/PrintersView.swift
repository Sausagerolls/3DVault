import SwiftUI
import UniformTypeIdentifiers
import VaultKit

/// Live status of every printer, with camera, controls and the print queue.
struct PrintersView: View {
    @Environment(AppState.self) private var state
    let open: (Int) -> Void
    @State private var machines: [Machine] = []
    @State private var loaded = false
    @State private var error: String?
    @State private var showSetup = false
    #if DEBUG
    @State private var testCamera: Int?
    #endif

    private var isAdmin: Bool { state.user?.isAdmin == true }

    var body: some View {
        ScrollView {
            LazyVStack(spacing: 16) {
                if isAdmin && !machines.isEmpty {
                    HStack {
                        Spacer()
                        Button { showSetup = true } label: { Label("Manage Printers", systemImage: "gearshape") }
                            .buttonStyle(.bordered)
                            .help("Pair printers and change their settings")
                    }
                }
                ForEach(machines) { m in
                    PrinterCard(machine: m, open: open) { await refresh() }
                }
            }
            .padding(16)
            .frame(maxWidth: 760)
            .frame(maxWidth: .infinity)
        }
        .overlay {
            if loaded && machines.isEmpty {
                ContentUnavailableView {
                    Label("No Printers", systemImage: "printer")
                } description: {
                    Text(error ?? (isAdmin ? "Pair a printer to send prints to it." : "An admin can add printers."))
                } actions: {
                    if isAdmin {
                        Button("Add Printer") { showSetup = true }.buttonStyle(.borderedProminent)
                    }
                }
            } else if !loaded {
                ProgressView()
            }
        }
        .navigationTitle("Printers")
        .sheet(isPresented: $showSetup, onDismiss: { Task { await refresh() } }) {
            NavigationStack {
                PrinterSetupView()
                    .toolbar {
                        ToolbarItem(placement: .confirmationAction) { Button("Done") { showSetup = false } }
                    }
            }
            #if os(macOS)
            .frame(minWidth: 520, idealWidth: 580, minHeight: 460, idealHeight: 640, maxHeight: 700)
            #endif
        }
        #if DEBUG && os(iOS)
        .fullScreenCover(isPresented: Binding(get: { testCamera != nil }, set: { if !$0 { testCamera = nil } })) {
            if let testCamera { CameraFullScreenView(machineId: testCamera) { self.testCamera = nil } }
        }
        #endif
        #if DEBUG
        .task {
            // Testing: VAULT_TEST_CAMERA=<printer id> opens that camera full screen.
            if let id = ProcessInfo.processInfo.environment["VAULT_TEST_CAMERA"].flatMap(Int.init) {
                try? await Task.sleep(for: .seconds(1))
                #if os(macOS)
                CameraWindow.open(machineId: id, state: state)
                #else
                testCamera = id
                #endif
            }
            // Testing: VAULT_TEST_SETUP=1 opens printer setup.
            if ProcessInfo.processInfo.environment["VAULT_TEST_SETUP"] != nil {
                try? await Task.sleep(for: .seconds(1))
                showSetup = true
            }
        }
        #endif
        .refreshable { await refresh() }
        .task {
            // Poll while visible; the server keeps the live connections.
            while !Task.isCancelled {
                await refresh()
                try? await Task.sleep(for: .seconds(2))
            }
        }
        // The first fetch can be cancelled as the screen slides in on iPhone, leaving it empty
        // until a pull to refresh. An unstructured task isn't tied to that transition.
        .onAppear { Task { await refresh() } }
    }

    private func refresh() async {
        guard let client = state.client else { return }
        do {
            machines = try await client.machines()
            error = nil
            loaded = true
        } catch is CancellationError {
            return
        } catch let e as URLError where e.code == .cancelled {
            return
        } catch {
            if !loaded { self.error = error.localizedDescription }
            loaded = true
        }
    }
}

private struct PrinterCard: View {
    @Environment(AppState.self) private var state
    let machine: Machine
    let open: (Int) -> Void
    let refresh: () async -> Void
    @State private var confirmCancel = false
    @State private var busy = false
    @State private var alarmError: String?
    @State private var showQueue = false
    @State private var editing: MachineDraft?
    @State private var kinds: [MachineKind] = []
    @State private var fullScreen = false
    @State private var pickingFile = false
    @State private var uploading = false
    @State private var uploadNote: String?

    private var s: PrinterStatus { machine.status }

    var body: some View {
        VStack(alignment: .leading, spacing: 12) {
            HStack {
                VStack(alignment: .leading, spacing: 2) {
                    Text(machine.name).font(.headline)
                    StateBadge(state: s.state)
                }
                Spacer()
                if let n = s.nozzle?.temp {
                    tempLabel("Nozzle", n, s.nozzle?.target)
                }
                if let b = s.bed?.temp {
                    tempLabel("Bed", b, s.bed?.target)
                }
                if state.user?.isAdmin == true {
                    Button { editPrinter() } label: { Label("Settings", systemImage: "gearshape") }
                        #if os(iOS)
                        // The word doesn't fit beside the temperatures on a phone.
                        .labelStyle(.iconOnly)
                        #endif
                        .buttonStyle(.bordered)
                        .controlSize(.small)
                        .padding(.leading, 8)
                        .help("Change this printer's settings")
                }
            }

            if !machine.cameraFeeds.isEmpty {
                PrinterCameras(machine: machine) { openCamera() }
            }

            if let job = machine.activeJob {
                Button { if let id = job.modelId { open(id) } } label: {
                    VStack(alignment: .leading, spacing: 6) {
                        HStack {
                            Text(job.modelName).font(.subheadline.weight(.semibold)).lineLimit(1)
                            Spacer()
                            Text("\(Int(s.progress ?? job.progress))%").font(.subheadline.monospacedDigit())
                        }
                        ProgressView(value: (s.progress ?? job.progress) / 100)
                        HStack {
                            if let l = s.layer, let t = s.totalLayers { Text("Layer \(l) of \(t)") }
                            Spacer()
                            if let r = formatDuration(s.remainingS), s.isBusy { Text("\(r) left") }
                        }
                        .font(.caption).foregroundStyle(.secondary)
                        if s.state == "printing", let r = s.remainingS, r > 0 {
                            Text("Done about \(formatFinishTime(.now.addingTimeInterval(TimeInterval(r))))")
                                .font(.caption).foregroundStyle(.secondary)
                                .frame(maxWidth: .infinity, alignment: .trailing)
                        }
                    }
                }
                .buttonStyle(.plain)
                HStack {
                    if s.state == "paused" {
                        Button { control("resume") } label: { Label("Resume", systemImage: "play.fill") }
                            .buttonStyle(.borderedProminent)
                    } else {
                        Button { control("pause") } label: { Label("Pause", systemImage: "pause.fill") }
                            .buttonStyle(.bordered)
                            .disabled(s.state != "printing")
                    }
                    Button(role: .destructive) { confirmCancel = true } label: { Label("Stop", systemImage: "stop.fill") }
                        .buttonStyle(.bordered)
                    #if os(iOS)
                    Spacer()
                    alarmButton(job)
                    #endif
                }
                .disabled(busy)
            } else if let msg = s.message, !msg.isEmpty, (s.alerts ?? []).isEmpty {
                Text(msg).font(.callout).foregroundStyle(s.state == "failed" ? .red : .secondary)
            }

            ForEach(s.alerts ?? []) { alert in PrinterAlertRow(alert: alert) }

            if machine.plateCycler == true {
                CyclerPlatesRow(machine: machine)
            }
            SpoolRow(machine: machine)

            if machine.needsClear {
                HStack {
                    Label(clearMessage, systemImage: "exclamationmark.triangle.fill")
                        .font(.callout).foregroundStyle(.orange)
                    Spacer()
                    Button("Bed Cleared") { clearBed() }
                        .buttonStyle(.borderedProminent)
                        .disabled(busy || s.isBusy)
                }
            }

            HStack {
                Button { pickingFile = true } label: {
                    Label(uploading ? "Uploading…" : "Upload G-code", systemImage: "square.and.arrow.up")
                }
                .buttonStyle(.bordered)
                .controlSize(.small)
                .disabled(uploading || !machine.enabled)
                .help("Add a G-code file or sliced 3MF to this printer's queue")
                if uploading { ProgressView().controlSize(.small) }
                if let uploadNote {
                    Text(uploadNote).font(.caption).foregroundStyle(.secondary).lineLimit(2)
                }
            }
            .fileImporter(isPresented: $pickingFile, allowedContentTypes: Self.printFileTypes) { result in
                if case .success(let url) = result { queueFile(url) }
            }

            #if os(macOS)
            // In a three-column window a NavigationLink opens in the detail column, covering the
            // model details, with no way back. A sheet opens and closes cleanly.
            Button { showQueue = true } label: { queueLabel }
                .buttonStyle(.plain)
                .sheet(isPresented: $showQueue) {
                    NavigationStack {
                        PrintQueueView(machine: machine) { id in
                            showQueue = false
                            open(id)
                        }
                        .toolbar {
                            ToolbarItem(placement: .confirmationAction) {
                                Button("Done") { showQueue = false }
                            }
                        }
                    }
                    .frame(minWidth: 460, idealWidth: 520, minHeight: 420, idealHeight: 560)
                }
            #else
            NavigationLink {
                PrintQueueView(machine: machine, open: open)
            } label: {
                queueLabel
            }
            .buttonStyle(.plain)
            #endif
        }
        .sheet(item: $editing) { draft in
            NavigationStack {
                MachineEditor(draft: draft, kinds: kinds) { await refresh() }
            }
            #if os(macOS)
            .frame(minWidth: 480, idealWidth: 520, minHeight: 460, idealHeight: 620, maxHeight: 680)
            #endif
        }
        #if os(iOS)
        .fullScreenCover(isPresented: $fullScreen) {
            CameraFullScreenView(machineId: machine.id) { fullScreen = false }
        }
        #endif
        .task {
            // Testing: VAULT_TEST_QUEUE=1 opens each printer's queue.
            if ProcessInfo.processInfo.environment["VAULT_TEST_QUEUE"] != nil { showQueue = true }
        }
        .padding(16)
        .background(Color.cardBackground, in: RoundedRectangle(cornerRadius: 16))
        .confirmationDialog("Stop this print?", isPresented: $confirmCancel, titleVisibility: .visible) {
            Button("Stop Print", role: .destructive) { control("cancel") }
        } message: {
            Text("The printer stops and the job can't be resumed.")
        }
    }

    private var queueLabel: some View {
        HStack {
            Label(machine.queued == 0 ? "Queue and history" : "\(machine.queued) waiting in queue", systemImage: "list.bullet")
            Spacer()
            if machine.queued > 0, let total = formatDuration(machine.queueS.flatMap { $0 > 0 ? $0 : nil }) {
                Text((machine.queueUnknown ?? 0) > 0 ? "at least \(total)" : total)
                    .foregroundStyle(.secondary)
                    .monospacedDigit()
            }
            Image(systemName: "chevron.right").foregroundStyle(.tertiary)
        }
        .font(.callout)
        .contentShape(Rectangle())
    }

    #if os(iOS)
    /// Sets an alarm for the estimated finish, or shows the one already set and removes it.
    @ViewBuilder private func alarmButton(_ job: PrintJob) -> some View {
        let alarms = PrintAlarms.shared
        if let entry = alarms.entries[job.id] {
            Button { alarms.remove(jobId: job.id) } label: {
                Label(entry.date.map { formatFinishTime($0) } ?? "Alarm", systemImage: "alarm.fill")
            }
            .buttonStyle(.borderedProminent)
            .accessibilityHint("Removes the alarm")
        } else if s.state == "printing", let r = s.remainingS, r > 60 {
            Button {
                Task {
                    do {
                        try await alarms.add(jobId: job.id, modelName: job.modelName, at: .now.addingTimeInterval(TimeInterval(r)))
                    } catch {
                        alarmError = error.localizedDescription
                    }
                }
            } label: {
                Label("Alarm", systemImage: "alarm")
            }
            .buttonStyle(.bordered)
            .accessibilityHint("Sets an alarm for the estimated finish time")
            .alert("Couldn't Set Alarm", isPresented: Binding(get: { alarmError != nil }, set: { if !$0 { alarmError = nil } })) {
                Button("OK") {}
            } message: {
                Text(alarmError ?? "")
            }
        }
    }
    #endif

    private func tempLabel(_ name: String, _ temp: Double, _ target: Double?) -> some View {
        VStack(alignment: .trailing, spacing: 0) {
            Text("\(Int(temp))°\(target.map { $0 > 0 ? " / \(Int($0))°" : "" } ?? "")").font(.callout.monospacedDigit())
            Text(name).font(.caption2).foregroundStyle(.secondary)
        }
        .padding(.leading, 8)
    }

    private func openCamera() {
        #if os(macOS)
        CameraWindow.open(machineId: machine.id, state: state)
        #else
        fullScreen = true
        #endif
    }

    private func editPrinter() {
        guard let client = state.client else { return }
        Task {
            do {
                kinds = try await client.machineKinds()
                editing = MachineDraft(machine: machine)
            } catch {
                state.report(error)
            }
        }
    }

    private func control(_ action: String) {
        run { try await $0.control(machine: machine.id, action) }
    }

    private static let printFileTypes: [UTType] = {
        let types = ["gcode", "3mf", "bgcode", "gco", "g"].compactMap { UTType(filenameExtension: $0) }
        return types.isEmpty ? [.data] : types
    }()

    private func queueFile(_ url: URL) {
        guard let client = state.client else { return }
        uploading = true
        uploadNote = nil
        Task {
            let scoped = url.startAccessingSecurityScopedResource()
            defer { if scoped { url.stopAccessingSecurityScopedResource() } }
            do {
                let plates = try await client.queueFile(machine: machine.id, file: url)
                uploadNote = plates > 1 ? "Added plate 1 of \(plates) to the queue" : "Added \(url.lastPathComponent) to the queue"
                successHaptic()
            } catch {
                state.report(error)
            }
            uploading = false
            await refresh()
            let shown = uploadNote
            try? await Task.sleep(for: .seconds(8))
            if uploadNote == shown { uploadNote = nil }
        }
    }

    private var clearMessage: String {
        guard machine.plateCycler == true, machine.swapPending == true else { return "Clear the bed before the next print starts." }
        return (machine.cyclerLeft ?? 0) > 0
            ? "The plate cycler swaps the plate before the next print."
            : "Load plates into the plate cycler, or clear the bed, before the next print starts."
    }

    private func clearBed() {
        run { try await $0.bedCleared(machine: machine.id) }
    }

    private func run(_ op: @escaping (APIClient) async throws -> Void) {
        guard let client = state.client else { return }
        busy = true
        Task {
            do {
                try await op(client)
                successHaptic()
            } catch {
                state.report(error)
            }
            await refresh()
            busy = false
        }
    }
}

/// One of the printer's errors or warnings, with what it means and a link to the maker's help.
struct PrinterAlertRow: View {
    let alert: PrinterAlert

    var body: some View {
        HStack(alignment: .top, spacing: 8) {
            Image(systemName: alert.severity == "info" ? "info.circle.fill" : "exclamationmark.triangle.fill")
                .foregroundStyle(colour)
            VStack(alignment: .leading, spacing: 2) {
                Text(alert.text.isEmpty ? "The printer reported a problem. Check the printer screen." : alert.text)
                    .font(.callout)
                    .fixedSize(horizontal: false, vertical: true)
                HStack(spacing: 6) {
                    Text("Code \(alert.code)")
                    if let url = URL(string: alert.url) {
                        Link("What to do", destination: url)
                    }
                }
                .font(.caption)
                .foregroundStyle(.secondary)
            }
        }
        .textSelection(.enabled)
    }

    private var colour: Color {
        switch alert.severity {
        case "error": .red
        case "warning": .orange
        default: .secondary
        }
    }
}

struct StateBadge: View {
    let state: String

    var body: some View {
        Text(label)
            .font(.caption.weight(.semibold))
            .padding(.horizontal, 8)
            .padding(.vertical, 2)
            .background(color.opacity(0.15), in: Capsule())
            .foregroundStyle(color)
    }

    private var label: String {
        switch state {
        case "idle": "Ready"
        case "preparing": "Preparing"
        case "printing": "Printing"
        case "paused": "Paused"
        case "finished": "Finished"
        case "failed": "Failed"
        case "queued": "Queued"
        case "uploading": "Sending"
        case "cancelled": "Cancelled"
        case "needs_clear": "Clear bed"
        default: "Offline"
        }
    }

    private var color: Color {
        switch state {
        case "idle", "finished": .green
        case "printing", "preparing", "uploading": .blue
        case "paused", "queued", "needs_clear": .orange
        case "failed": .red
        default: .gray
        }
    }
}

/// Fresh plates loaded in the plate cycler, which whoever loads plates updates here.
private struct CyclerPlatesRow: View {
    @Environment(AppState.self) private var state
    let machine: Machine
    @State private var loaded: Int?
    @State private var saving = false
    @State private var error: String?

    var body: some View {
        let max = machine.cyclerPlates ?? 0
        let count = loaded ?? machine.cyclerLeft ?? 0
        VStack(alignment: .leading, spacing: 4) {
            HStack {
                Label("Plate cycler", systemImage: "square.stack.3d.up")
                    .font(.callout)
                Spacer()
                Stepper(value: Binding(get: { count }, set: { set($0) }), in: 0...Swift.max(max, 0)) {
                    Text("\(count) of \(max) loaded")
                        .font(.callout.monospacedDigit())
                        .foregroundStyle(count > 0 ? Color.secondary : Color.orange)
                }
                .fixedSize()
                .disabled(saving)
                if count < max {
                    Button("Full") { set(max) }
                        .buttonStyle(.bordered)
                        .controlSize(.small)
                        .disabled(saving)
                        .help("The cycler is full of fresh plates")
                }
            }
            if let error {
                Text(error).font(.caption).foregroundStyle(.red)
            }
        }
        .onChange(of: machine.cyclerLeft) { loaded = nil }
    }

    private func set(_ n: Int) {
        guard let client = state.client else { return }
        loaded = n
        saving = true
        Task {
            defer { saving = false }
            do {
                try await client.setCyclerPlates(machine: machine.id, loaded: n)
                error = nil
                state.changed()
            } catch {
                self.error = error.localizedDescription
                loaded = nil
            }
        }
    }
}

/// The filament spool on the printer's card, with what's left and a way to record a new one.
private struct SpoolRow: View {
    let machine: Machine
    @State private var editing: SpoolSheet.Mode?

    var body: some View {
        HStack {
            if let s = machine.spool {
                let low = s.leftG < s.weightG * 0.1
                VStack(alignment: .leading, spacing: 2) {
                    Label("\(s.material) \(s.diameter.formatted()) mm: about \(Int(s.leftG)) g of \(Int(s.weightG)) g left", systemImage: "circle.circle")
                        .font(.callout)
                        .foregroundStyle(low ? Color.orange : Color.primary)
                    if let n = machine.queueWarnings, n > 0 {
                        Text("\(n) waiting \(n == 1 ? "print needs" : "prints need") a look")
                            .font(.caption).foregroundStyle(.orange)
                    }
                }
                Spacer()
                Menu("Spool") {
                    Button { editing = .new } label: { Label("New Spool Loaded…", systemImage: "plus.circle") }
                    Button { editing = .left } label: { Label("Correct What's Left…", systemImage: "scalemass") }
                }
                .fixedSize()
                .controlSize(.small)
            } else {
                Label("No spool recorded", systemImage: "circle.circle").font(.callout).foregroundStyle(.secondary)
                Spacer()
                Button("New Spool…") { editing = .new }
                    .buttonStyle(.bordered)
                    .controlSize(.small)
                    .help("Record the filament spool you've loaded, so the queue can warn when a print won't fit")
            }
        }
        .sheet(item: $editing) { mode in SpoolSheet(machine: machine, mode: mode) }
    }
}

/// Record a newly loaded spool, or correct what's left on the one loaded.
struct SpoolSheet: View {
    enum Mode: String, Identifiable { case new, left; var id: String { rawValue } }
    @Environment(AppState.self) private var state
    @Environment(\.dismiss) private var dismiss
    let machine: Machine
    let mode: Mode
    @State private var material = "PLA"
    @State private var diameter = 1.75
    @State private var weight = 1000.0
    @State private var left = 0.0
    @State private var saving = false
    @State private var error: String?

    var body: some View {
        NavigationStack {
            Form {
                Section {
                    TextField("Material", text: $material)
                    Picker("Common materials", selection: $material) {
                        ForEach(spoolMaterials, id: \.self) { Text($0).tag($0) }
                        if !spoolMaterials.contains(material) { Text(material.isEmpty ? "Other" : material).tag(material) }
                    }
                    Picker("Diameter", selection: $diameter) {
                        Text("1.75 mm").tag(1.75)
                        Text("2.85 mm").tag(2.85)
                    }
                    TextField("Filament on a full spool (g)", value: $weight, format: .number)
                    #if os(iOS)
                        .keyboardType(.decimalPad)
                    #endif
                    if mode == .left {
                        TextField("Filament left (g)", value: $left, format: .number)
                        #if os(iOS)
                            .keyboardType(.decimalPad)
                        #endif
                    }
                } footer: {
                    Text(mode == .new
                         ? "Use the filament weight on the label, not counting the spool itself. Each print 3DVault runs takes off what its slicer expected it to use."
                         : "Weigh the spool and take off the empty spool's weight. Prints started outside 3DVault aren't counted, so correct it now and then.")
                }
                if let error {
                    Text(error).foregroundStyle(.red)
                }
                if mode == .left {
                    Section {
                        Button("Spool Taken Off", role: .destructive) { run { try await $0.clearSpool(machine: machine.id) } }
                    }
                }
            }
            .formStyle(.grouped)
            .navigationTitle(mode == .new ? "New Spool" : "Spool")
            .toolbar {
                ToolbarItem(placement: .cancellationAction) { Button("Cancel") { dismiss() } }
                ToolbarItem(placement: .confirmationAction) {
                    Button(mode == .new ? "Load" : "Save") {
                        let (m, d, w, l) = (material.trimmingCharacters(in: .whitespaces), diameter, weight, mode == .left ? left : nil)
                        run { try await $0.setSpool(machine: machine.id, material: m, diameter: d, weightG: w, leftG: l) }
                    }
                    .disabled(saving || material.trimmingCharacters(in: .whitespaces).isEmpty || weight <= 0)
                }
            }
        }
        #if os(macOS)
        .frame(minWidth: 380, minHeight: 320)
        #endif
        .onAppear {
            let s = machine.spool
            material = s?.material ?? machine.installedFilament?.split(separator: " ").first.map(String.init) ?? "PLA"
            if material.isEmpty { material = "PLA" }
            diameter = s?.diameter ?? 1.75
            weight = s?.weightG ?? 1000
            left = (s?.leftG ?? weight).rounded()
        }
    }

    private func run(_ op: @escaping (APIClient) async throws -> Machine) {
        guard let client = state.client else { return }
        saving = true
        Task {
            defer { saving = false }
            do {
                _ = try await op(client)
                state.changed()
                dismiss()
            } catch {
                self.error = error.localizedDescription
            }
        }
    }
}

/// The printer's cameras on its card, with a switch between them when there's more than one.
private struct PrinterCameras: View {
    let machine: Machine
    let openFullScreen: () -> Void
    @AppStorage private var selection: String
    @State private var image: PlatformImage?
    @State private var failed = false

    init(machine: Machine, openFullScreen: @escaping () -> Void) {
        self.machine = machine
        self.openFullScreen = openFullScreen
        _selection = AppStorage(wrappedValue: "", cameraFeedKey(machine.id))
    }

    var body: some View {
        let feeds = machine.cameraFeeds
        let feed = feeds.first { $0.id == selection } ?? feeds.first
        Group {
            if let image {
                Image(platformImage: image).resizable().aspectRatio(contentMode: .fit)
            } else {
                Color.black.opacity(0.08).aspectRatio(16 / 9, contentMode: .fit)
                    .overlay {
                        if failed {
                            Label("No picture from \(feed?.name ?? "the camera")", systemImage: "video.slash")
                                .font(.callout).foregroundStyle(.secondary)
                        } else {
                            ProgressView()
                        }
                    }
            }
        }
        .clipShape(RoundedRectangle(cornerRadius: 12))
        .cameraPictures(feed, fullScreen: false, image: $image, failed: $failed)
        .overlay(alignment: .topLeading) {
            CameraFeedPicker(feeds: feeds, selection: Binding(get: { feed?.id ?? "" }, set: { selection = $0 }))
                .padding(8)
        }
        .overlay(alignment: .topTrailing) {
            Button(action: openFullScreen) {
                Label("Full Screen", systemImage: "arrow.up.left.and.arrow.down.right")
                    .font(.caption.weight(.semibold))
                    .padding(.horizontal, 10)
                    .padding(.vertical, 6)
                    .background(.ultraThinMaterial, in: Capsule())
            }
            .buttonStyle(.plain)
            .padding(8)
            .help("Show the camera full screen")
        }
    }
}

/// Waiting jobs and recent history for one printer.
struct PrintQueueView: View {
    @Environment(AppState.self) private var state
    let machine: Machine
    let open: (Int) -> Void
    // Kept apart so the 4-second refresh doesn't redraw the waiting list, and cancel a drag,
    // when only the running print's progress has changed.
    @State private var waiting: [PrintJob] = []
    @State private var history: [PrintJob] = []

    var body: some View {
        List {
            // The server lists waiting jobs in the order they will print.
            if !waiting.isEmpty {
                Section {
                    ForEach(Array(waiting.enumerated()), id: \.element.id) { index, j in
                        // On a Mac a row that is a button takes the mouse, so the row can't be
                        // dragged. Open the model from the context menu there instead.
                        JobRow(job: j, place: index + 1, open: open, opensOnClick: !isMac)
                            .swipeActions {
                                Button("Remove", role: .destructive) { cancel(j) }
                            }
                            .contextMenu {
                                if isMac, let id = j.modelId {
                                    Button { open(id) } label: { Label("Open Model", systemImage: "cube") }
                                    Divider()
                                }
                                Button { move(j, to: 0) } label: { Label("Print Next", systemImage: "arrow.up.to.line") }
                                    .disabled(index == 0)
                                Button { move(j, to: index - 1) } label: { Label("Move Up", systemImage: "arrow.up") }
                                    .disabled(index == 0)
                                Button { move(j, to: index + 1) } label: { Label("Move Down", systemImage: "arrow.down") }
                                    .disabled(index == waiting.count - 1)
                                Divider()
                                Button(role: .destructive) { cancel(j) } label: { Label("Remove", systemImage: "trash") }
                            }
                    }
                    .onMove { from, to in reorder(from: from, to: to) }
                } header: {
                    HStack {
                        Text("Waiting")
                        Spacer()
                        if let total = queueTotal { Text(total).textCase(nil).monospacedDigit() }
                    }
                } footer: {
                    if waiting.count > 1 {
                        #if os(iOS)
                        Text("Touch and hold a print to change the order.")
                        #else
                        Text("Drag prints to change the order, or right-click one.")
                        #endif
                    }
                }
            }
            Section("History") {
                ForEach(history) { j in
                    JobRow(job: j, open: open, retry: canRetry(j) ? { retry(j) } : nil)
                        .swipeActions {
                            if canRetry(j) {
                                Button("Retry") { retry(j) }.tint(.accentColor)
                            }
                        }
                }
            }
        }
        .navigationTitle(machine.name)
        .overlay {
            if waiting.isEmpty && history.isEmpty { ContentUnavailableView("No Prints Yet", systemImage: "printer") }
        }
        .refreshable { await load() }
        .task {
            while !Task.isCancelled {
                await load()
                try? await Task.sleep(for: .seconds(4))
            }
        }
    }

    /// Time to work through the queue: what's left of the running print plus the slicer
    /// estimates of the waiting prints.
    private var queueTotal: String? {
        let running = history.first { ["printing", "paused", "uploading"].contains($0.state) }
        let known = waiting.reduce(0) { $0 + ($1.estimateS ?? 0) } + (running?.remainingS ?? 0)
        let unknown = waiting.filter { ($0.estimateS ?? 0) == 0 }.count
        guard known > 0, let total = formatDuration(known) else { return nil }
        if unknown > 0 { return "At least \(total)" }
        return "\(total) · done about \(formatFinishTime(.now.addingTimeInterval(TimeInterval(known))))"
    }

    private var isMac: Bool {
        #if os(macOS)
        true
        #else
        false
        #endif
    }

    private func canRetry(_ j: PrintJob) -> Bool {
        (j.state == "failed" || j.state == "cancelled") && j.fileId != nil
    }

    private func retry(_ j: PrintJob) {
        Task {
            do {
                try await state.client?.retryJob(j.id)
                successHaptic()
            } catch {
                state.report(error)
            }
            await load()
        }
    }

    private func move(_ j: PrintJob, to index: Int) {
        guard let from = waiting.firstIndex(of: j), index >= 0, index < waiting.count else { return }
        // onMove's destination counts positions before the move, so moving down needs one more.
        reorder(from: IndexSet(integer: from), to: index > from ? index + 1 : index)
    }

    private func reorder(from: IndexSet, to: Int) {
        var order = waiting
        order.move(fromOffsets: from, toOffset: to)
        let ids = order.map(\.id)
        // Show the new order straight away, then save it.
        waiting = order
        Task {
            do {
                try await state.client?.reorderQueue(machine: machine.id, jobIds: ids)
            } catch {
                state.report(error)
            }
            await load()
        }
    }

    private func load() async {
        guard let client = state.client else { return }
        guard let j = try? await client.printJobs(machineId: machine.id) else { return }
        let w = j.filter { $0.state == "queued" }
        let h = j.filter { $0.state != "queued" }
        if w != waiting { waiting = w }
        if h != history { history = h }
    }

    private func cancel(_ j: PrintJob) {
        Task {
            do {
                try await state.client?.cancelJob(j.id)
            } catch {
                state.report(error)
            }
            await load()
        }
    }
}

struct JobRow: View {
    let job: PrintJob
    var showMachine = false
    /// Place in the printer's queue, for waiting jobs.
    var place: Int?
    let open: (Int) -> Void
    var retry: (() -> Void)?
    var opensOnClick = true

    var body: some View {
        // The retry button sits beside the row's own button rather than inside it, so a tap on
        // it doesn't also open the model.
        HStack {
            if opensOnClick {
                Button { if let id = job.modelId { open(id) } } label: { details }
                    .buttonStyle(.plain)
            } else {
                details
            }
            if let retry {
                Button("Retry", action: retry)
                    .buttonStyle(.bordered)
                    .controlSize(.small)
                    .help("Add this print to the end of the printer's queue again")
            }
            StateBadge(state: job.state)
        }
    }

    private var details: some View {
        HStack {
            if let place {
                Text("\(place)").font(.callout.monospacedDigit()).foregroundStyle(.secondary).frame(minWidth: 18)
            }
            VStack(alignment: .leading, spacing: 2) {
                Text(job.modelName).lineLimit(1)
                Text([showMachine ? job.machineName : nil, job.external == true ? "Started outside 3DVault" : job.user, (job.finishedAt ?? job.createdAt).formatted(date: .abbreviated, time: .shortened)]
                    .compactMap { $0 }.joined(separator: " · "))
                    .font(.caption).foregroundStyle(.secondary)
                if job.state == "queued" {
                    Text([formatDuration(job.estimateS.flatMap { $0 > 0 ? $0 : nil }).map { "Takes about \($0)" } ?? "No time estimate in the file",
                          job.filamentG.flatMap { $0 > 0 ? "\(Int($0.rounded())) g" : nil }].compactMap { $0 }.joined(separator: " · "))
                        .font(.caption).foregroundStyle(.secondary)
                    if let warning = job.warning, !warning.isEmpty {
                        Label(warning, systemImage: "exclamationmark.triangle.fill")
                            .font(.caption).foregroundStyle(.orange)
                            .fixedSize(horizontal: false, vertical: true)
                    }
                }
                if !job.error.isEmpty {
                    Text(job.error).font(.caption).foregroundStyle(.red)
                        .fixedSize(horizontal: false, vertical: true)
                    if let link = job.errorUrl.flatMap(URL.init(string:)) {
                        Link("What to do", destination: link).font(.caption)
                    }
                }
            }
            Spacer()
        }
        .contentShape(Rectangle())
    }
}
