import ActivityKit
import SwiftUI
import VaultKit
import WidgetKit

@main
struct VaultWidgets: WidgetBundle {
    var body: some Widget {
        PrintActivityWidget()
        PrinterWidget()
        AllPrintersWidget()
    }
}

typealias PrintEntry = PrintersActivityAttributes.Entry

/// Lock Screen and Dynamic Island view of this person's prints. One print looks as it always
/// has; with more, the Lock Screen lists them, and the Dynamic Island shows the one that
/// needs someone or finishes soonest, with a count of the others.
struct PrintActivityWidget: Widget {
    var body: some WidgetConfiguration {
        ActivityConfiguration(for: PrintersActivityAttributes.self) { context in
            ActivityPanel {
                LockScreenView(prints: context.state.prints)
            }
            .activityBackgroundTint(Color.black.opacity(0.85))
                .activitySystemActionForegroundColor(.white)
                .widgetURL(url(context.state.prints))
        } dynamicIsland: { context in
            let prints = context.state.prints
            let first = prints.first
            return DynamicIsland {
                DynamicIslandExpandedRegion(.leading) {
                    if prints.count == 1, let first {
                        Label(first.printerName, systemImage: "printer.fill")
                            .font(.caption).lineLimit(1)
                    }
                }
                DynamicIslandExpandedRegion(.trailing) {
                    if prints.count == 1, let first {
                        Remaining(entry: first).font(.title3.monospacedDigit().bold())
                    }
                }
                DynamicIslandExpandedRegion(.bottom) {
                    if prints.count > 1 {
                        VStack(spacing: 8) {
                            ForEach(prints.prefix(2)) { PrintRow(entry: $0) }
                        }
                    } else if let first {
                        VStack(alignment: .leading, spacing: 6) {
                            Text(first.modelName).font(.headline).lineLimit(1)
                            PrintProgress(entry: first)
                            Text(detail(first)).font(.caption).foregroundStyle(.secondary)
                        }
                    }
                }
            } compactLeading: {
                if let first {
                    HStack(spacing: 4) {
                        Image(systemName: stateIcon(first)).foregroundStyle(stateTint(first))
                        if prints.count > 1 {
                            Text("+\(prints.count - 1)").font(.caption2.bold()).foregroundStyle(.secondary)
                        }
                    }
                }
            } compactTrailing: {
                if let first { Remaining(entry: first).monospacedDigit().frame(maxWidth: 64) }
            } minimal: {
                if let first { PrintProgress(entry: first, circular: true) }
            }
            .widgetURL(url(prints))
        }
    }

    /// One print opens its model; several open the Printers tab.
    private func url(_ prints: [PrintEntry]) -> URL? {
        if prints.count == 1, let p = prints.first, p.modelId > 0 { return URL(string: "threedvault://model/\(p.modelId)") }
        return URL(string: "threedvault://printers")
    }
}

/// Keeps the Lock Screen view readable wherever it's shown. In full colour it draws its own
/// dark panel with light text, so it doesn't depend on the system's background (on a Mac,
/// through iPhone Mirroring, the system's text was dark on a dark background). When the
/// system tints or desaturates it, the system's own text colours are used.
private struct ActivityPanel<Content: View>: View {
    @Environment(\.widgetRenderingMode) private var mode
    @ViewBuilder let content: Content

    var body: some View {
        if mode == .fullColor {
            content
                .padding(16)
                .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .leading)
                .background(Color(white: 0.09))
                .foregroundStyle(.white)
                .environment(\.colorScheme, .dark)
        } else {
            content.padding(16)
        }
    }
}

private struct LockScreenView: View {
    let prints: [PrintEntry]

    var body: some View {
        if prints.count == 1, let p = prints.first {
            VStack(alignment: .leading, spacing: 8) {
                HStack {
                    Image(systemName: stateIcon(p)).foregroundStyle(stateTint(p))
                    Text(p.modelName).font(.headline).lineLimit(1)
                    Spacer()
                    Remaining(entry: p).font(.title2.monospacedDigit().bold())
                }
                PrintProgress(entry: p)
                HStack {
                    Text(p.printerName)
                    Spacer()
                    Text(detail(p))
                }
                .font(.caption)
                .foregroundStyle(.secondary)
            }
        } else {
            VStack(alignment: .leading, spacing: 10) {
                ForEach(prints.prefix(2)) { PrintRow(entry: $0) }
                if prints.count > 2 {
                    Text("\(prints.count - 2) more").font(.caption).foregroundStyle(.secondary)
                }
            }
        }
    }
}

/// One print among several: printer, model, time left, a progress bar and what's happening.
private struct PrintRow: View {
    let entry: PrintEntry

    var body: some View {
        VStack(alignment: .leading, spacing: 4) {
            HStack(spacing: 6) {
                Image(systemName: stateIcon(entry)).foregroundStyle(stateTint(entry))
                Text(entry.printerName).font(.subheadline.bold()).lineLimit(1).layoutPriority(1)
                Text(entry.modelName).font(.subheadline).foregroundStyle(.secondary).lineLimit(1)
                Spacer(minLength: 4)
                Remaining(entry: entry).font(.subheadline.monospacedDigit().bold())
            }
            if entry.isRunning {
                PrintProgress(entry: entry)
            }
            Text(detail(entry)).font(.caption2).foregroundStyle(entry.state == "printing" ? Color.secondary : stateTint(entry)).lineLimit(1)
        }
    }
}

/// Counts down to the estimated finish by itself while printing; otherwise shows the last percentage.
private struct Remaining: View {
    let entry: PrintEntry

    var body: some View {
        if entry.state == "printing", let end = entry.endDate, end > .now {
            Text(timerInterval: Date.now...end, countsDown: true)
                .multilineTextAlignment(.trailing)
        } else if entry.state == "finished" {
            Text("Done")
        } else {
            Text("\(Int(entry.progress))%")
        }
    }
}

/// A progress bar the system advances on its own between the app's checks.
private struct PrintProgress: View {
    let entry: PrintEntry
    var circular = false

    var body: some View {
        Group {
            if entry.state == "printing", let start = entry.startDate, let end = entry.endDate, start < end {
                if circular {
                    ProgressView(timerInterval: start...end, countsDown: false) { EmptyView() } currentValueLabel: { EmptyView() }
                        .progressViewStyle(.circular)
                } else {
                    ProgressView(timerInterval: start...end, countsDown: false) { EmptyView() } currentValueLabel: { EmptyView() }
                }
            } else if circular {
                ProgressView(value: entry.progress, total: 100).progressViewStyle(.circular)
            } else {
                ProgressView(value: entry.progress, total: 100)
            }
        }
        .tint(stateTint(entry))
    }
}

private func stateIcon(_ e: PrintEntry) -> String {
    switch e.state {
    case "finished": "checkmark.circle.fill"
    case "failed": "xmark.octagon.fill"
    case "paused": "pause.circle.fill"
    case "cancelled": "stop.circle.fill"
    default: "printer.fill"
    }
}

private func stateTint(_ e: PrintEntry) -> Color {
    switch e.state {
    case "finished": .green
    case "failed", "cancelled": .red
    default: ProSettings.theme.color
    }
}

private func detail(_ e: PrintEntry) -> String {
    switch e.state {
    case "finished": return "Finished. Clear the bed."
    case "failed": return e.error?.isEmpty == false ? e.error! : "Failed"
    case "cancelled": return "Stopped"
    case "paused": return "Paused"
    case "uploading": return "Sending to printer…"
    default:
        var parts: [String] = []
        if let l = e.layer, let t = e.totalLayers { parts.append("Layer \(l)/\(t)") }
        parts.append(e.endDate.map { "Done about \(formatFinishTime($0))" } ?? "Printing")
        return parts.joined(separator: " · ")
    }
}
