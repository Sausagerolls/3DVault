import SwiftUI
import VaultKit

/// A spool's colour as a dot.
struct SpoolSwatch: View {
    let colour: String
    var size: CGFloat = 14

    var body: some View {
        Circle()
            .fill(Color(hex: colour) ?? .gray.opacity(0.4))
            .overlay(Circle().strokeBorder(.secondary.opacity(0.4), lineWidth: 1))
            .frame(width: size, height: size)
            .accessibilityHidden(true)
    }
}

/// What's left on a spool, as a bar.
struct SpoolLeftBar: View {
    let spool: Spool

    var body: some View {
        let fraction = spool.weightG > 0 ? min(max(spool.leftG / spool.weightG, 0), 1) : 0
        ProgressView(value: fraction)
            .tint(fraction < 0.1 ? .orange : (Color(hex: spool.colour) ?? .accentColor))
            .accessibilityLabel("\(Int(spool.leftG)) grams of \(Int(spool.weightG)) left")
    }
}

/// The spools loaded on a printer, on its card: one per AMS slot, and the printer's own holder.
struct LoadedSpoolRow: View {
    let machine: Machine

    var body: some View {
        VStack(alignment: .leading, spacing: 6) {
            let bays = machine.amsSlots ?? []
            if !bays.isEmpty {
                Text("AMS").font(.caption.weight(.semibold)).foregroundStyle(.secondary)
                ForEach(bays) { bay in SpoolSlotRow(machine: machine, bay: bay) }
            }
            SpoolSlotRow(machine: machine, bay: nil)
            if let n = machine.queueWarnings, n > 0 {
                Text("\(n) waiting \(n == 1 ? "print needs" : "prints need") a look")
                    .font(.caption).foregroundStyle(.orange)
            }
        }
    }
}

/// One place for a spool on a printer, an AMS slot or the printer's own holder, with a menu
/// to load a spool from the library there.
struct SpoolSlotRow: View {
    @Environment(AppState.self) private var state
    let machine: Machine
    /// nil for the printer's own holder.
    let bay: AmsBay?
    @State private var library: [Spool] = []
    @State private var adding = false
    @State private var error: String?

    private var spool: Spool? { bay == nil ? machine.spool : bay?.spool }
    private var hasAms: Bool { !(machine.amsSlots ?? []).isEmpty }

    var body: some View {
        VStack(alignment: .leading, spacing: 4) {
            HStack(spacing: 8) {
                SpoolSwatch(colour: spool?.colour ?? bay?.color ?? "", size: bay == nil ? 14 : 12)
                    .opacity(spool == nil && (bay?.type ?? "").isEmpty ? 0.3 : 1)
                VStack(alignment: .leading, spacing: 2) {
                    HStack(spacing: 4) {
                        if let bay {
                            Text(bay.label).foregroundStyle(.secondary)
                            if bay.active { Image(systemName: "arrowtriangle.right.fill").font(.caption2).foregroundStyle(.tint).accessibilityLabel("Feeding now") }
                        } else if hasAms {
                            Text("External").foregroundStyle(.secondary)
                        }
                        if let s = spool {
                            Text(s.title).lineLimit(1)
                        } else if let bay, !bay.type.isEmpty {
                            Text(bay.type).lineLimit(1)
                        } else if bay != nil {
                            Text("Empty").foregroundStyle(.secondary)
                        } else {
                            Text("No spool loaded").foregroundStyle(.secondary)
                        }
                    }
                    .font(.callout)
                    if let s = spool {
                        Text(detail(s)).font(.caption).foregroundStyle(.secondary).lineLimit(1)
                    } else if let bay, !bay.type.isEmpty {
                        Text("Not from the spool library" + (bay.remaining.map { " · about \($0)% left" } ?? ""))
                            .font(.caption).foregroundStyle(.secondary).lineLimit(1)
                    }
                }
                Spacer()
                Menu(spool == nil ? "Load" : "Change") {
                    ForEach(library) { s in
                        Button { load(s.id) } label: {
                            Text("\(s.title) · \(s.material) · \(Int(s.leftG)) g" + (s.whereLoaded.map { " · in \($0)" } ?? ""))
                        }
                        .disabled(s.id == spool?.id)
                    }
                    if !library.isEmpty { Divider() }
                    Button { adding = true } label: { Label("New Spool…", systemImage: "plus") }
                    if spool != nil {
                        Button { load(nil) } label: { Label("Unload", systemImage: "eject") }
                    }
                }
                .fixedSize()
                .controlSize(.small)
                .task { library = (try? await state.client?.spools()) ?? [] }
            }
            if let s = spool { SpoolLeftBar(spool: s) }
            if let warning = bay?.warning, !warning.isEmpty {
                Text(warning).font(.caption).foregroundStyle(.orange)
            }
            if let error { Text(error).font(.caption).foregroundStyle(.red) }
        }
        .sheet(isPresented: $adding) {
            NavigationStack {
                SpoolEditor(draft: SpoolDraft()) { saved in load(saved.id) }
            }
        }
    }

    private func detail(_ s: Spool) -> String {
        var parts = ["\(s.material) \(s.diameter.formatted()) mm", "\(Int(s.leftG)) of \(Int(s.weightG)) g left"]
        if let kg = formatMoney(s.costPerKg, s.currency) { parts.append("\(kg)/kg") }
        return parts.joined(separator: " · ")
    }

    private func load(_ id: Int?) {
        guard let client = state.client else { return }
        Task {
            do {
                try await client.loadSpool(machine: machine.id, spool: id, slot: bay?.slot)
                error = nil
                state.changed()
                library = (try? await client.spools()) ?? library
            } catch {
                self.error = error.localizedDescription
            }
        }
    }
}

/// Every spool, with what's left, what it cost and what it's been used for.
struct SpoolLibraryView: View {
    @Environment(AppState.self) private var state
    @State private var spools: [Spool] = []
    @State private var showFinished = false
    @State private var currency = "GBP"
    @State private var editing: SpoolDraft?
    @State private var error: String?
    @State private var loaded = false
    @State private var deleting: Spool?

    private var isAdmin: Bool { state.user?.isAdmin == true }

    var body: some View {
        List {
            if let error { Text(error).foregroundStyle(.red) }
            ForEach(spools) { s in
                row(s)
                    .contentShape(Rectangle())
                    .onTapGesture { editing = SpoolDraft(spool: s) }
                    .contextMenu { menu(s) }
                    .swipeActions { Button("Delete", role: .destructive) { delete(s) } }
            }
            Section {
                Toggle("Show used-up spools", isOn: $showFinished)
                if isAdmin {
                    Picker("Currency", selection: Binding(get: { currency }, set: { setCurrency($0) })) {
                        ForEach(Self.currencies(including: currency), id: \.self) { Text($0).tag($0) }
                    }
                }
            } footer: {
                Text("Load a spool on a printer from its card. Each print 3DVault runs takes the filament its slicer expected off the loaded spool, and records what it cost. Prints started from the printer's screen aren't counted, so correct what's left now and then.")
                    .fixedSize(horizontal: false, vertical: true)
            }
        }
        .overlay {
            if loaded && spools.isEmpty {
                ContentUnavailableView {
                    Label("No Spools", systemImage: "circle.circle")
                } description: {
                    Text("Add the spools you have, with what you paid, to track what's left and what each print costs.")
                } actions: {
                    Button("New Spool") { editing = SpoolDraft() }.buttonStyle(.borderedProminent)
                }
            }
        }
        .navigationTitle("Spool Library")
        .toolbar {
            ToolbarItem(placement: .primaryAction) {
                Button { editing = SpoolDraft() } label: { Label("New Spool", systemImage: "plus") }
            }
        }
        .sheet(item: Binding(get: { editing.map(EditingSpool.init) }, set: { editing = $0?.draft })) { e in
            NavigationStack {
                SpoolEditor(draft: e.draft) { _ in Task { await load() } }
            }
        }
        .confirmationDialog("Delete \(deleting?.title ?? "spool")?", isPresented: Binding(get: { deleting != nil }, set: { if !$0 { deleting = nil } }), titleVisibility: .visible) {
            Button("Delete", role: .destructive) {
                if let s = deleting { run { try await $0.deleteSpool(s.id) } }
                deleting = nil
            }
        } message: {
            Text("Prints keep the filament and cost they recorded.")
        }
        .task(id: showFinished) { await load() }
        .refreshable { await load() }
    }

    private func row(_ s: Spool) -> some View {
        HStack(spacing: 12) {
            SpoolSwatch(colour: s.colour, size: 22)
            VStack(alignment: .leading, spacing: 3) {
                Text(s.title).lineLimit(1)
                Text([s.nickname?.isEmpty == false ? [s.brand, s.name].filter { !$0.isEmpty }.joined(separator: " ") : nil,
                      s.material, "\(s.diameter.formatted()) mm", s.whereLoaded.map { "in \($0)" }, s.finishedAt != nil ? "used up" : nil]
                    .compactMap { $0 }.filter { !$0.isEmpty }.joined(separator: " · "))
                    .font(.caption).foregroundStyle(.secondary)
                    .lineLimit(2)
                SpoolLeftBar(spool: s).frame(maxWidth: 220)
            }
            Spacer()
            VStack(alignment: .trailing, spacing: 3) {
                Text("\(Int(s.leftG)) g left").font(.callout.monospacedDigit())
                if let price = formatMoney(s.price > 0 ? s.price : nil, s.currency) {
                    Text("\(price) · \(formatMoney(s.costPerKg, s.currency) ?? "")/kg").font(.caption).foregroundStyle(.secondary)
                }
                Text("\(s.prints) \(s.prints == 1 ? "print" : "prints")" + (s.spent > 0 ? " · \(formatMoney(s.spent, s.currency) ?? "") used" : ""))
                    .font(.caption).foregroundStyle(.secondary)
            }
        }
        .opacity(s.finishedAt == nil ? 1 : 0.55)
        .padding(.vertical, 2)
    }

    @ViewBuilder
    private func menu(_ s: Spool) -> some View {
        Button { editing = SpoolDraft(spool: s) } label: { Label("Edit…", systemImage: "pencil") }
        Button { editing = SpoolDraft(spool: s, copy: true) } label: { Label("Duplicate…", systemImage: "plus.square.on.square") }
        if s.finishedAt == nil {
            Button { finish(s, true) } label: { Label("Used Up", systemImage: "checkmark.circle") }
        } else {
            Button { finish(s, false) } label: { Label("Restore", systemImage: "arrow.uturn.backward") }
        }
        Divider()
        Button(role: .destructive) { delete(s) } label: { Label("Delete", systemImage: "trash") }
    }

    private func load() async {
        guard let client = state.client else { return }
        do {
            spools = try await client.spools(finished: showFinished)
            currency = (try? await client.spoolCurrency()) ?? currency
            error = nil
        } catch {
            self.error = error.localizedDescription
        }
        loaded = true
    }

    private func run(_ op: @escaping (APIClient) async throws -> Void) {
        guard let client = state.client else { return }
        Task {
            do {
                try await op(client)
                state.changed()
            } catch {
                self.error = error.localizedDescription
            }
            await load()
        }
    }

    private func finish(_ s: Spool, _ finished: Bool) {
        run { try await $0.saveSpool(SpoolDraft(spool: s), finished: finished) }
    }

    private func delete(_ s: Spool) { deleting = s }

    private func setCurrency(_ code: String) {
        currency = code
        run { _ = try await $0.setSpoolCurrency(code) }
    }

    static func currencies(including code: String) -> [String] {
        var list = ["GBP", "EUR", "USD", "CAD", "AUD", "NZD", "CHF", "SEK", "NOK", "DKK", "PLN", "JPY", "CNY"]
        if !list.contains(code) { list.insert(code, at: 0) }
        return list
    }

    private struct EditingSpool: Identifiable {
        let draft: SpoolDraft
        var id: String { draft.id.map(String.init) ?? "new-\(draft.brand)-\(draft.name)" }
    }
}

/// Add a spool to the library, or edit one.
struct SpoolEditor: View {
    @Environment(AppState.self) private var state
    @Environment(\.dismiss) private var dismiss
    @State var draft: SpoolDraft
    var saved: (Spool) -> Void = { _ in }
    @State private var brands: [String] = []
    @State private var colour = Color.gray
    @State private var hasColour = false
    @State private var weighed: Double?
    @State private var saving = false
    @State private var error: String?

    var body: some View {
        Form {
            Section {
                TextField("Manufacturer", text: $draft.brand, prompt: Text("Bambu Lab, Polymaker, eSun…"))
                if !brands.isEmpty {
                    Picker("Known manufacturers", selection: $draft.brand) {
                        Text("Other").tag(brands.contains(draft.brand) ? "" : draft.brand)
                        ForEach(brands, id: \.self) { Text($0).tag($0) }
                    }
                }
                TextField("Material", text: $draft.material)
                Picker("Common materials", selection: $draft.material) {
                    ForEach(spoolMaterials, id: \.self) { Text($0).tag($0) }
                    if !spoolMaterials.contains(draft.material) { Text(draft.material.isEmpty ? "Other" : draft.material).tag(draft.material) }
                }
                TextField("Name or colour", text: $draft.name, prompt: Text("Basic Blue, Galaxy Black…"))
                TextField("Nickname", text: $draft.nickname, prompt: Text("Optional: Red #2, Spool A…"))
                Toggle("Colour", isOn: $hasColour)
                if hasColour {
                    ColorPicker("Spool colour", selection: $colour, supportsOpacity: false)
                }
                Picker("Diameter", selection: $draft.diameter) {
                    Text("1.75 mm").tag(1.75)
                    Text("2.85 mm").tag(2.85)
                }
            }
            Section {
                number("Filament on a full spool (g)", $draft.weightG)
                number("Price paid", $draft.price)
                if draft.id != nil {
                    number("Filament left (g)", Binding(get: { draft.leftG ?? draft.weightG }, set: { draft.leftG = $0 }))
                }
                number("Empty spool weight (g)", $draft.emptyWeightG)
                if draft.emptyWeightG > 0 {
                    HStack {
                        TextField("Weighed spool (g)", value: $weighed, format: .number)
                        #if os(iOS)
                            .keyboardType(.decimalPad)
                        #endif
                        Button("Use") {
                            if let weighed { draft.leftG = min(max(weighed - draft.emptyWeightG, 0), draft.weightG) }
                        }
                        .disabled(weighed == nil)
                    }
                }
            } footer: {
                Text("Use the filament weight on the label, not counting the spool itself. With the empty spool's weight, you can weigh the spool to set what's left. Prices are in the currency set in the spool library.")
            }
            Section {
                TextField("Notes", text: $draft.notes, axis: .vertical)
            }
            if let error { Text(error).foregroundStyle(.red) }
        }
        .formStyle(.grouped)
        .navigationTitle(draft.id == nil ? "New Spool" : "Edit Spool")
        .toolbar {
            ToolbarItem(placement: .cancellationAction) { Button("Cancel") { dismiss() } }
            ToolbarItem(placement: .confirmationAction) {
                Button(draft.id == nil ? "Add" : "Save") { save() }
                    .disabled(saving || draft.material.trimmingCharacters(in: .whitespaces).isEmpty || draft.weightG <= 0)
            }
        }
        #if os(macOS)
        .frame(minWidth: 420, minHeight: 520)
        #endif
        .onAppear {
            if let c = Color(hex: draft.colour) { colour = c; hasColour = true }
        }
        .task {
            let all = (try? await state.client?.spools(finished: true)) ?? []
            brands = Array(Set(all.map(\.brand).filter { !$0.isEmpty })).sorted()
        }
    }

    private func number(_ title: String, _ value: Binding<Double>) -> some View {
        TextField(title, value: value, format: .number)
        #if os(iOS)
            .keyboardType(.decimalPad)
        #endif
    }

    private func save() {
        guard let client = state.client else { return }
        var d = draft
        d.colour = hasColour ? colour.hexString : ""
        saving = true
        Task {
            defer { saving = false }
            do {
                let s = try await client.saveSpool(d)
                state.changed()
                saved(s)
                dismiss()
            } catch {
                self.error = error.localizedDescription
            }
        }
    }
}
