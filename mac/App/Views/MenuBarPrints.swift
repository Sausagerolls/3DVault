import SwiftUI
import VaultKit

/// 3DVault Pro: print progress in the menu bar. The menu bar shows the print finishing soonest;
/// the menu lists every printer.
@MainActor @Observable
final class MenuBarMonitor {
    private(set) var machines: [Machine] = []
    private(set) var failed = false
    private var task: Task<Void, Never>?

    func start(_ client: APIClient?) {
        task?.cancel()
        guard let client else {
            machines = []
            return
        }
        task = Task { [weak self] in
            while !Task.isCancelled {
                do {
                    let ms = try await client.machines()
                    self?.machines = ms
                    self?.failed = false
                } catch {
                    self?.failed = true
                }
                let busy = self?.machines.contains { $0.status.isBusy } ?? false
                try? await Task.sleep(for: .seconds(busy ? 20 : 60))
            }
        }
    }

    func stop() {
        task?.cancel()
        task = nil
    }

    var busy: [Machine] {
        machines.filter { $0.status.isBusy }.sorted { ($0.status.remainingS ?? .max) < ($1.status.remainingS ?? .max) }
    }
}

struct MenuBarLabel: View {
    let monitor: MenuBarMonitor

    var body: some View {
        if let m = monitor.busy.first {
            let s = m.status
            Image(systemName: s.state == "paused" ? "pause.circle" : "printer.fill")
            Text("\(Int(s.progress ?? m.activeJob?.progress ?? 0))%" + (monitor.busy.count > 1 ? " +\(monitor.busy.count - 1)" : ""))
        } else {
            Image(systemName: "printer")
        }
    }
}

struct MenuBarContent: View {
    @Environment(AppState.self) private var state
    @Environment(\.openWindow) private var openWindow
    let monitor: MenuBarMonitor

    var body: some View {
        VStack(alignment: .leading, spacing: 12) {
            if state.client == nil {
                Text("Sign in to 3DVault to see your printers.").foregroundStyle(.secondary)
            } else if monitor.machines.isEmpty {
                Text(monitor.failed ? "Can't reach the server." : "No printers yet.").foregroundStyle(.secondary)
            } else {
                ForEach(monitor.machines) { MenuBarPrinterRow(machine: $0) }
            }
            Divider()
            HStack {
                Button("Open 3DVault") {
                    openWindow(id: "main")
                    NSApp.activate(ignoringOtherApps: true)
                }
                Spacer()
                Button("Quit") { NSApp.terminate(nil) }
            }
        }
        .padding(14)
        .frame(width: 300)
    }
}

private struct MenuBarPrinterRow: View {
    let machine: Machine

    var body: some View {
        let s = machine.status
        VStack(alignment: .leading, spacing: 4) {
            HStack {
                Text(machine.name).font(.headline).lineLimit(1)
                Spacer()
                Text(stateLabel(s.state)).font(.caption).foregroundStyle(s.state == "failed" ? .red : .secondary)
            }
            if s.isBusy {
                if let title = machine.activeJob?.modelName {
                    Text(title).font(.caption).foregroundStyle(.secondary).lineLimit(1)
                }
                let progress = s.progress ?? machine.activeJob?.progress ?? 0
                ProgressView(value: progress, total: 100)
                HStack {
                    Text("\(Int(progress))%").monospacedDigit()
                    if let l = s.layer, let t = s.totalLayers { Text("Layer \(l)/\(t)").foregroundStyle(.secondary) }
                    Spacer()
                    if s.state == "printing", let r = s.remainingS, r > 0 {
                        Text("Done about \(formatFinishTime(.now.addingTimeInterval(TimeInterval(r))))").foregroundStyle(.secondary)
                    }
                }
                .font(.caption)
            }
        }
    }

    private func stateLabel(_ state: String) -> String {
        switch state {
        case "printing": "Printing"
        case "preparing": "Preparing"
        case "paused": "Paused"
        case "finished": "Finished"
        case "failed": "Failed"
        case "idle": "Ready"
        default: "Offline"
        }
    }
}
