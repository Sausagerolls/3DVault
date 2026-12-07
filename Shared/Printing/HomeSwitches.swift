import SwiftUI
import VaultKit

/// On/off buttons for the Home Assistant switches attached to a printer, on its card.
struct HomeSwitchesRow<Trailing: View>: View {
    @Environment(AppState.self) private var state
    let machine: Machine
    /// Shown after the switches, on the same line: the printer card's "off after print" button.
    @ViewBuilder var trailing: () -> Trailing
    @State private var busy: Int?
    @State private var confirmOff: HomeSwitch?
    @State private var confirmMessage = ""
    @State private var error: String?

    var body: some View {
        if let switches = machine.switches, !switches.isEmpty {
            VStack(alignment: .leading, spacing: 4) {
                HStack(spacing: 6) {
                    ForEach(switches) { w in
                        Button { flip(w) } label: {
                            Label("\(w.name): \(w.on == nil ? "?" : w.on! ? "On" : "Off")", systemImage: w.symbol)
                                .lineLimit(1)
                        }
                        .buttonStyle(.bordered)
                        .tint(w.on == true ? .accentColor : .secondary)
                        .controlSize(.small)
                        .disabled(busy == w.id || (w.on == nil && !w.error.isEmpty))
                        .help(w.error.isEmpty ? "Turn \(w.name) \(w.on == true ? "off" : "on")" : w.error)
                    }
                    trailing()
                }
                ForEach(switches.filter { $0.offAt != nil }) { w in
                    Text(offText(w)).font(.caption).foregroundStyle(.secondary)
                }
                if let error { Text(error).font(.caption).foregroundStyle(.red) }
            }
            .confirmationDialog(
                "Turn \(confirmOff?.name ?? "it") off?",
                isPresented: Binding(get: { confirmOff != nil }, set: { if !$0 { confirmOff = nil } }),
                titleVisibility: .visible
            ) {
                Button("Turn Off", role: .destructive) {
                    if let w = confirmOff { send(w, on: false, force: true) }
                }
            } message: {
                Text(confirmMessage)
            }
        }
    }

    private func offText(_ w: HomeSwitch) -> String {
        let date = ISO8601DateFormatter().date(from: w.offAt ?? "")
        let minutes = date.map { max(0, Int(ceil($0.timeIntervalSinceNow / 60))) } ?? 0
        return minutes > 0 ? "\(w.name) turns off in \(minutes) min" : "\(w.name) turns off once the nozzle has cooled"
    }

    private func flip(_ w: HomeSwitch) {
        let on = !(w.on ?? false)
        // Ask before cutting a printer's power, so it isn't switched off by accident.
        if !on && w.role == "power" {
            let printing = ["preparing", "printing", "paused"].contains(machine.status.state)
            confirmMessage = printing ? "\(machine.name) is printing. Turning it off ruins the print." : "\(machine.name) turns off."
            confirmOff = w
            return
        }
        send(w, on: on, force: false)
    }

    private func send(_ w: HomeSwitch, on: Bool, force: Bool) {
        guard let client = state.client else { return }
        busy = w.id
        Task {
            defer { busy = nil }
            do {
                try await client.setSwitch(w.id, on: on, force: force)
                error = nil
            } catch let e as APIError where e.status == 409 {
                confirmMessage = e.message
                confirmOff = w
            } catch {
                self.error = error.localizedDescription
            }
            state.changed()
        }
    }
}
