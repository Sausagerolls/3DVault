import SwiftUI
import VaultKit

struct SidebarView: View {
    @Environment(AppState.self) private var state
    @Binding var section: LibrarySection?
    @AppStorage("sidebar.collections") private var showCollections = true
    @AppStorage("sidebar.categories") private var showCategories = true
    @AppStorage("sidebar.collapsedCategories") private var collapsedRaw = ""

    private var collapsed: Set<Int> { Set(collapsedRaw.split(separator: ",").compactMap { Int($0) }) }

    private func toggleCollapsed(_ id: Int) {
        var s = collapsed
        if s.contains(id) { s.remove(id) } else { s.insert(id) }
        collapsedRaw = s.sorted().map(String.init).joined(separator: ",")
    }

    private func disclosure(_ item: (category: VaultKit.Category, depth: Int, hasChildren: Bool)) -> some View {
        Button { withAnimation { toggleCollapsed(item.category.id) } } label: {
            Image(systemName: "chevron.right")
                .font(.caption2.weight(.semibold))
                .foregroundStyle(.secondary)
                .rotationEffect(.degrees(collapsed.contains(item.category.id) ? 0 : 90))
                .frame(width: 14, height: 14)
                .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .opacity(item.hasChildren ? 1 : 0)
        .disabled(!item.hasChildren)
        .accessibilityLabel(collapsed.contains(item.category.id) ? "Expand" : "Collapse")
    }
    @AppStorage("sidebar.tags") private var showTags = false
    @State private var showSettings = false
    @State private var importing = false

    var body: some View {
        List(selection: $section) {
            if !state.offline {
                Section {
                    Button { pickFiles() } label: {
                        Label("Upload Files", systemImage: "square.and.arrow.up")
                            .font(.headline)
                            .frame(maxWidth: .infinity)
                            .padding(.vertical, 8)
                    }
                    .buttonStyle(.glassProminent)
                    .tint(.orange)
                    .contextMenu {
                        Button { state.newCollection() } label: { Label("New Collection…", systemImage: "rectangle.stack.badge.plus") }
                        Button { state.newCategory() } label: { Label("New Category…", systemImage: "folder.badge.plus") }
                    }
                    .listRowBackground(Color.clear)
                    .listRowInsets(EdgeInsets())
                }
            }

            Section {
                row("Library", "square.grid.2x2", state.stats?.models).tag(LibrarySection.all)
                row("Untriaged", "tray", state.stats?.untriaged).tag(LibrarySection.untriaged)
                row("Favourites", "heart", nil).tag(LibrarySection.favourites)
                row("Has Problems", "flag", nil).tag(LibrarySection.flagged)
                row("Offline", "arrow.down.circle", state.pins.pinned.count).tag(LibrarySection.pinned)
                row("Printers", "printer", nil).tag(LibrarySection.printers)
                row("Spools", "circle.circle", nil).tag(LibrarySection.spools)
                row("Print Uploads", "arrow.up.doc", state.stats?.uploads).tag(LibrarySection.uploads)
            }

            if !pinnedRows.isEmpty {
                Section("Pinned") {
                    ForEach(pinnedRows, id: \.pin) { r in
                        row(r.name, r.icon, r.count)
                            .tag(r.pin.section)
                            .contextMenu { menu(for: r.pin) }
                    }
                    .onMove { state.movePins(from: $0, to: $1) }
                }
            }

            Section("Collections", isExpanded: $showCollections) {
                ForEach(state.collections) { c in
                    row(c.name, c.isSmart ? "gearshape.2" : "rectangle.stack", c.count)
                        .tag(LibrarySection.collection(c.id))
                        .contextMenu { menu(for: .collection(c.id)) }
                }
                if !state.offline {
                    newRow("New Collection") { state.newCollection { section = .collection($0) } }
                }
            }

            Section(isExpanded: $showCategories) {
                ForEach(state.sidebarCategoryRows(collapsed: collapsed), id: \.category.id) { item in
                    HStack(spacing: 4) {
                        disclosure(item)
                        Label(item.category.name, systemImage: "folder")
                    }
                        .badge(item.category.count)
                        .padding(.leading, CGFloat(item.depth) * 16)
                        .tag(LibrarySection.category(item.category.id))
                        .contextMenu { menu(for: .category(item.category.id)) }
                        .draggable(CategoryDrag.payload(item.category.id)) { Label(item.category.name, systemImage: "folder").padding(8) }
                        .categoryDropTarget(item.category.id)
                }
                if !state.offline {
                    newRow("New Category") { state.newCategory { section = .category($0) } }
                }
            } header: {
                Text("Categories")
                    .frame(maxWidth: .infinity, alignment: .leading)
                    .categoryDropTarget(nil)
            }

            Section("Tags", isExpanded: $showTags) {
                ForEach(state.tags) { t in
                    row(t.name, "tag", t.count)
                        .tag(LibrarySection.tag(t.name))
                        .contextMenu { menu(for: .tag(t.name)) }
                }
                if state.tags.isEmpty {
                    Text("Tags appear here once models have them.").font(.footnote).foregroundStyle(.secondary)
                }
            }

            Section {
                row("Trash", "trash", nil).tag(LibrarySection.trash)
                Button { showSettings = true } label: {
                    Label("Settings", systemImage: "gearshape")
                }
            }
        }
        .listStyle(.sidebar)
        .navigationTitle("3DVault")
        .refreshable { await state.refreshTaxonomy() }
        .toolbar {
            ToolbarItem(placement: .topBarLeading) {
                Button { showSettings = true } label: {
                    Label("Settings", systemImage: state.offline ? "wifi.slash" : "gearshape")
                }
            }
            if state.offline {
                ToolbarItem(placement: .topBarTrailing) {
                    Button("Retry") {
                        Task {
                            await state.reconnect(delays: [0])
                            if state.offline { state.show("Can't reach the server.", isError: true) }
                        }
                    }
                }
            }
        }
        .sheet(isPresented: $showSettings) { SettingsView() }
        .fileImporter(isPresented: $importing, allowedContentTypes: [.item, .folder], allowsMultipleSelection: true) { result in
            switch result {
            case .success(let urls): state.stageForUpload(urls)
            case .failure(let error): state.report(error)
            }
        }
    }

    /// Same as the library's: reset a picker binding left stuck when the picker was swiped away.
    private func pickFiles() {
        guard importing else { importing = true; return }
        importing = false
        Task { @MainActor in
            try? await Task.sleep(for: .milliseconds(150))
            importing = true
        }
    }

    private func row(_ title: String, _ icon: String, _ count: Int?) -> some View {
        Label(title, systemImage: icon).badge(count ?? 0)
    }

    private func newRow(_ title: String, action: @escaping () -> Void) -> some View {
        Button(action: action) {
            Label(title, systemImage: "plus").foregroundStyle(.tint)
        }
    }

    private struct PinnedRow {
        let pin: SidebarPin
        let name: String
        let icon: String
        let count: Int?
    }

    /// Pins whose target still exists, in the user's order.
    private var pinnedRows: [PinnedRow] {
        state.sidebarPins.compactMap { pin in
            switch pin {
            case .category(let id):
                guard let c = state.categories.first(where: { $0.id == id }) else { return nil }
                return PinnedRow(pin: pin, name: c.name, icon: "folder", count: c.count)
            case .collection(let id):
                guard let c = state.collections.first(where: { $0.id == id }) else { return nil }
                return PinnedRow(pin: pin, name: c.name, icon: c.isSmart ? "gearshape.2" : "rectangle.stack", count: c.count)
            case .tag(let name):
                guard let t = state.tags.first(where: { $0.name == name }) else { return nil }
                return PinnedRow(pin: pin, name: t.name, icon: "tag", count: t.count)
            }
        }
    }

    @ViewBuilder
    private func menu(for pin: SidebarPin) -> some View {
        Button {
            state.togglePin(pin)
        } label: {
            state.isPinned(pin) ? Label("Unpin from Sidebar", systemImage: "pin.slash") : Label("Pin to Sidebar", systemImage: "pin")
        }
        if !state.offline {
            switch pin {
            case .category(let id):
                if let c = state.categories.first(where: { $0.id == id }) {
                    Button { state.newCategory(parent: c) { section = .category($0) } } label: { Label("New Subcategory…", systemImage: "folder.badge.plus") }
                    Button { state.renameCategory(c) } label: { Label("Rename…", systemImage: "pencil") }
                    if c.parentId != nil {
                        Button { state.moveCategory(c.id, to: nil) } label: { Label("Move to Top Level", systemImage: "arrow.up.to.line") }
                    }
                    Button(role: .destructive) { state.deleteCategory(c) { leave(.category(id)) } } label: { Label("Delete…", systemImage: "trash") }
                }
            case .collection(let id):
                if let c = state.collections.first(where: { $0.id == id }), state.canEditCollection(c) {
                    Button { state.renameCollection(c) } label: { Label("Rename…", systemImage: "pencil") }
                    Toggle(isOn: Binding(get: { c.shared }, set: { state.setCollectionShared(c, $0) })) {
                        Label("Shared with Everyone", systemImage: "person.2")
                    }
                    Button(role: .destructive) { state.deleteCollection(c) { leave(.collection(id)) } } label: { Label("Delete…", systemImage: "trash") }
                }
            case .tag(let name):
                if let t = state.tags.first(where: { $0.name == name }) {
                    Button { state.renameTag(t) } label: { Label("Rename…", systemImage: "pencil") }
                    Button(role: .destructive) { state.deleteTag(t) { leave(.tag(name)) } } label: { Label("Delete…", systemImage: "trash") }
                }
            }
        }
    }

    /// Go back to the library if the section being shown was deleted.
    private func leave(_ s: LibrarySection) {
        if section == s { section = .all }
    }
}
