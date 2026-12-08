import SwiftUI
import VaultKit
import WidgetKit

// 3DVault Pro: every printer at a glance, with what each is printing and when it'll be done.

struct AllPrintersEntry: TimelineEntry {
    struct Row: Identifiable {
        let id: Int
        var name: String
        var state: String
        var progress: Double
        var title: String?
        var endDate: Date?

        var isBusy: Bool { ["preparing", "printing", "paused"].contains(state) }
    }

    let date: Date
    var rows: [Row] = []
    var message: String?
    var locked = false

    static let placeholder = AllPrintersEntry(date: .now, rows: [
        Row(id: 1, name: "A1", state: "printing", progress: 64, title: "Planter", endDate: .now.addingTimeInterval(3600)),
        Row(id: 2, name: "A1 mini", state: "printing", progress: 23, title: "3DBenchy", endDate: .now.addingTimeInterval(1500)),
        Row(id: 3, name: "MK4", state: "idle", progress: 0),
    ])
}

struct AllPrintersProvider: TimelineProvider {
    func placeholder(in context: Context) -> AllPrintersEntry { .placeholder }

    func getSnapshot(in context: Context, completion: @escaping (AllPrintersEntry) -> Void) {
        if context.isPreview {
            completion(.placeholder)
            return
        }
        Task { completion(await entry()) }
    }

    func getTimeline(in context: Context, completion: @escaping (Timeline<AllPrintersEntry>) -> Void) {
        Task {
            let e = await entry()
            let next = Date.now.addingTimeInterval(e.rows.contains { $0.isBusy } ? 5 * 60 : 30 * 60)
            completion(Timeline(entries: [e], policy: .after(next)))
        }
    }

    private func entry() async -> AllPrintersEntry {
        guard ProSettings.isPro else { return AllPrintersEntry(date: .now, locked: true) }
        guard let client = SharedConfig.client() else { return AllPrintersEntry(date: .now, message: "Sign in to 3DVault") }
        guard let machines = try? await client.machines() else { return AllPrintersEntry(date: .now, message: "Can't reach the server") }
        let rows = machines.map { m in
            let s = m.status
            var row = AllPrintersEntry.Row(id: m.id, name: m.name, state: s.state, progress: s.progress ?? m.activeJob?.progress ?? 0,
                                           title: m.activeJob?.modelName)
            if s.state == "printing", let r = s.remainingS, r > 0 { row.endDate = .now.addingTimeInterval(TimeInterval(r)) }
            return row
        }
        // Busy printers first, the one finishing soonest at the top.
        .sorted { a, b in
            if a.isBusy != b.isBusy { return a.isBusy }
            return (a.endDate ?? .distantFuture) < (b.endDate ?? .distantFuture)
        }
        return AllPrintersEntry(date: .now, rows: rows, message: rows.isEmpty ? "No printers yet" : nil)
    }
}

struct AllPrintersWidget: Widget {
    static let kind = "AllPrintersWidget"

    var body: some WidgetConfiguration {
        StaticConfiguration(kind: Self.kind, provider: AllPrintersProvider()) { entry in
            AllPrintersView(entry: entry)
                .containerBackground(.fill.tertiary, for: .widget)
                .widgetURL(URL(string: "threedvault://printers"))
        }
        .configurationDisplayName("All Printers")
        .description("Every printer's progress at a glance. Part of 3DVault Pro.")
        .supportedFamilies([.systemMedium, .systemLarge])
    }
}

struct AllPrintersView: View {
    @Environment(\.widgetFamily) private var family
    let entry: AllPrintersEntry

    var body: some View {
        if entry.locked {
            VStack(spacing: 6) {
                Image(systemName: "lock.fill").font(.title2).foregroundStyle(ProSettings.theme.color)
                Text("All Printers is part of 3DVault Pro").font(.headline).multilineTextAlignment(.center)
                Text("Get it in 3DVault's Settings.").font(.caption).foregroundStyle(.secondary)
            }
            .frame(maxWidth: .infinity, maxHeight: .infinity)
        } else if let m = entry.message {
            Text(m).font(.callout).foregroundStyle(.secondary).frame(maxWidth: .infinity, maxHeight: .infinity)
        } else {
            let limit = family == .systemLarge ? 6 : 3
            VStack(alignment: .leading, spacing: family == .systemLarge ? 12 : 8) {
                ForEach(entry.rows.prefix(limit)) { AllPrintersRow(row: $0) }
                if entry.rows.count > limit {
                    Text("\(entry.rows.count - limit) more").font(.caption2).foregroundStyle(.secondary)
                }
                Spacer(minLength: 0)
            }
            .frame(maxWidth: .infinity, alignment: .leading)
        }
    }
}

private struct AllPrintersRow: View {
    let row: AllPrintersEntry.Row

    var body: some View {
        VStack(alignment: .leading, spacing: 3) {
            HStack(spacing: 6) {
                Text(row.name).font(.caption.bold()).lineLimit(1).layoutPriority(1)
                if row.isBusy, let t = row.title {
                    Text(t).font(.caption).foregroundStyle(.secondary).lineLimit(1)
                }
                Spacer(minLength: 4)
                trailing.font(.caption.monospacedDigit())
            }
            if row.isBusy {
                ProgressView(value: row.progress, total: 100).tint(ProSettings.theme.color)
            }
        }
    }

    @ViewBuilder private var trailing: some View {
        if row.state == "printing", let end = row.endDate, end > .now {
            Text(timerInterval: Date.now...end, countsDown: true).multilineTextAlignment(.trailing).frame(maxWidth: 70, alignment: .trailing)
        } else if row.state == "paused" {
            Text("Paused").foregroundStyle(.orange)
        } else {
            Text(label).foregroundStyle(row.state == "failed" ? .red : .secondary)
        }
    }

    private var label: String {
        switch row.state {
        case "printing": "\(Int(row.progress))%"
        case "preparing": "Preparing"
        case "finished": "Finished"
        case "failed": "Failed"
        case "idle": "Ready"
        default: "Offline"
        }
    }
}
