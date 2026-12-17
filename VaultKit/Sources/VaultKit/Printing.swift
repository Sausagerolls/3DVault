import Foundation

// MARK: - Printing types

public struct PrinterTemp: Codable, Hashable, Sendable {
    public let temp: Double?
    public let target: Double?
}

public struct AmsSlot: Codable, Hashable, Sendable {
    public let unit: Int
    public let slot: Int
    public let type: String
    public let color: String
    public let remaining: Int?
}

/// Bambu Lab print speed levels, by number.
public let printSpeeds: [(level: Int, name: String, symbol: String)] = [
    (1, "Silent", "tortoise"), (2, "Standard", "figure.walk"), (3, "Sport", "figure.run"), (4, "Ludicrous", "hare"),
]

public struct PrinterStatus: Codable, Hashable, Sendable {
    /// offline | idle | preparing | printing | paused | finished | failed
    public let state: String
    public let progress: Double?
    public let layer: Int?
    public let totalLayers: Int?
    public let remainingS: Int?
    public let file: String?
    public let nozzle: PrinterTemp?
    public let bed: PrinterTemp?
    public let ams: [AmsSlot]?
    public let message: String?
    /// Errors and warnings the printer reports. Older servers leave it out.
    public let alerts: [PrinterAlert]?
    /// The printer's light, or nil when it has none 3DVault can switch (or the server is older).
    public let light: Bool?
    /// Print speed level: 1 silent, 2 standard, 3 sport, 4 ludicrous. Nil when it can't be set
    /// (or the server is older).
    public let speed: Int?

    public var isBusy: Bool { ["preparing", "printing", "paused"].contains(state) }
}

/// An error or warning from the printer, with what it means and a link to the maker's help page.
public struct PrinterAlert: Codable, Hashable, Sendable, Identifiable {
    public let code: String
    /// Empty when the meaning isn't known.
    public let text: String
    public let url: String
    /// error | warning | info
    public let severity: String
    public var id: String { code }
}

public struct BedSize: Codable, Hashable, Sendable {
    public let x: Double
    public let y: Double
    public let z: Double
}

/// A printer 3DVault can send jobs to.
public struct Machine: Codable, Hashable, Identifiable, Sendable {
    public let id: Int
    public let name: String
    public let kind: String
    public let bed: BedSize?
    public let slicerPrinter: String?
    /// Older servers leave out the settings below, which only the printer setup needs.
    public let host: String?
    public let serial: String?
    public let hasSecret: Bool?
    public let printerId: Int?
    public let installedFilament: String?
    public let installedColour: String?
    /// Plate cycler settings. Older servers leave them out.
    public let plateCycler: Bool?
    public let cyclerGcode: String?
    public let cyclerCoolMinutes: Int?
    public let cyclerPlates: Int?
    /// Fresh plates loaded in the cycler.
    public let cyclerLeft: Int?
    /// A print finished, and the cycler swaps the plate before the next one.
    public let swapPending: Bool?
    /// Night mode: prints run at the slowest speed between these hours ("HH:MM", in nightTz).
    /// Older servers leave them out.
    public let nightMode: Bool?
    public let nightStart: String?
    public let nightEnd: String?
    public let nightTz: String?
    /// Night mode is slowing the print down now.
    public let nightNow: Bool?
    public let enabled: Bool
    public let needsClear: Bool
    public let hasCamera: Bool
    /// Network cameras added to the printer. Older servers leave it out.
    public let cameras: [MachineCamera]?
    public let formats: [String]
    public let status: PrinterStatus
    public let activeJob: PrintJob?
    public let queued: Int
    /// Slicer estimates of the waiting prints added up, in seconds, and how many had none.
    /// Older servers leave them out.
    public let queueS: Int?
    public let queueUnknown: Int?
    /// The spool loaded from the spool library on the printer's own holder (the external spool
    /// on a printer with an AMS), if any.
    public let spool: Spool?
    /// The printer's AMS slots with the spool loaded in each. Older servers leave it out.
    public let amsSlots: [AmsBay]?
    /// Currency of spool prices and print costs, such as "GBP".
    public let currency: String?
    /// Filament and cost the waiting prints need from the loaded spool.
    public let queueG: Double?
    public let queueCost: Double?
    /// Waiting prints that may not fit on the spool or were sliced for another material.
    public let queueWarnings: Int?
    /// The next print, when the loaded spool hasn't enough filament left for it. Only set between
    /// prints. Older servers leave it out.
    public let nextShort: ShortPrint?
    /// Home Assistant switches attached to the printer. Older servers leave it out.
    public let switches: [HomeSwitch]?
    /// The power switches go off once the current print ends. Older servers leave it out.
    public let powerOffAfter: Bool?

    public var hasPowerSwitch: Bool { switches?.contains { $0.role == "power" } ?? false }
}

/// A waiting print that needs more filament than the loaded spool has left.
public struct ShortPrint: Codable, Hashable, Sendable {
    public let jobId: Int
    public let name: String
    public let needsG: Double
    public let leftG: Double
    /// The AMS slot of the spool that's short, or nil for the printer's own holder.
    public let slot: Int?
    /// The short spool's name and id. Older servers leave them out.
    public let spool: String?
    public let spoolId: Int?
}

/// One AMS slot: what the printer reports in it and the spool from the library loaded there.
public struct AmsBay: Codable, Hashable, Identifiable, Sendable {
    /// The tray index as the printer numbers it: unit * 4 + index.
    public let slot: Int
    public let unit: Int
    public let index: Int
    /// The material the AMS reports, empty for an empty slot.
    public let type: String
    public let color: String
    public let remaining: Int?
    /// Whether this slot is feeding the printer now.
    public let active: Bool
    public let spool: Spool?
    /// Set when what the AMS reports doesn't match the loaded spool.
    public let warning: String
    public var id: Int { slot }
    public var label: String { amsSlotLabel(slot) }
}

/// "Slot 2" in the first AMS, "AMS 2 · Slot 1" in others.
public func amsSlotLabel(_ slot: Int) -> String {
    slot < 4 ? "Slot \(slot % 4 + 1)" : "AMS \(slot / 4 + 1) · Slot \(slot % 4 + 1)"
}

/// A Home Assistant switch, light, fan or toggle attached to a printer.
public struct HomeSwitch: Codable, Hashable, Identifiable, Sendable {
    public let id: Int
    public let entityId: String
    public let name: String
    /// power, light, fan or other.
    public let role: String
    public let autoOff: Bool
    public let autoOffMinutes: Int
    /// When auto-off is due after a print ended, as an ISO date.
    public let offAt: String?
    /// nil when the state isn't known.
    public let on: Bool?
    public let error: String

    public var symbol: String {
        switch role {
        case "power": "power"
        case "light": "lightbulb"
        case "fan": "fan"
        default: "switch.2"
        }
    }
}

/// A network camera watching a printer, as viewers see it.
public struct MachineCamera: Codable, Hashable, Identifiable, Sendable {
    public let id: Int
    public let name: String
    public let fps: Int
    public let height: Int
}

/// A network camera's settings, as admins edit them.
public struct CameraConfig: Codable, Hashable, Identifiable, Sendable {
    public let id: Int
    public let machineId: Int
    public let name: String
    public let url: String
    public let username: String
    public let hasPassword: Bool
    public let fps: Int
    public let height: Int
    public let enabled: Bool
}

/// A USB camera plugged into the machine the server runs on.
public struct CameraDevice: Codable, Hashable, Identifiable, Sendable {
    public let path: String
    public let name: String
    public let driver: String
    public let bus: String
    public let mjpeg: Bool
    public var id: String { path }
}

/// The editable settings of a network camera, new or existing.
public struct CameraDraft: Hashable, Identifiable, Sendable {
    public var id: Int?
    public var name = ""
    public var url = ""
    public var username = ""
    /// Left empty on an existing camera, the server keeps the one it has.
    public var password = ""
    public var hasPassword = false
    public var fps = 5
    public var height = 720
    public var enabled = true

    public static let frameRates = [1, 2, 5, 10, 15, 20, 25, 30]
    /// Heights the server scales to. 0 keeps the camera's own size.
    public static let heights = [0, 360, 480, 720, 1080, 1440]

    public init() {}

    public init(camera c: CameraConfig) {
        id = c.id
        name = c.name
        url = c.url
        username = c.username
        hasPassword = c.hasPassword
        fps = c.fps
        height = c.height
        enabled = c.enabled
    }

    var json: [String: JSONValue] {
        [
            "name": .string(name), "url": .string(url), "username": .string(username),
            "password": id != nil && password.isEmpty ? .null : .string(password),
            "fps": .number(Double(fps)), "height": .number(Double(height)), "enabled": .bool(enabled),
        ]
    }
}

/// A plate cycler 3DVault knows, and the G-code it runs to swap the plate.
public struct PlateCyclerPreset: Codable, Hashable, Identifiable, Sendable {
    public let id: String
    public let label: String
    public let gcode: String
}

/// A type of printer 3DVault can connect to, and the fields it needs to do so.
public struct MachineKind: Codable, Hashable, Identifiable, Sendable {
    public struct Field: Codable, Hashable, Identifiable, Sendable {
        public let key: String
        public let label: String
        public let secret: Bool
        public var id: String { key }
    }

    public let kind: String
    public let label: String
    public let fields: [Field]
    public var id: String { kind }
}

/// A printer that answered on the server's network.
public struct DiscoveredPrinter: Codable, Hashable, Identifiable, Sendable {
    public let kind: String
    public let serial: String
    public let host: String
    public let name: String
    public let model: String?
    public let lanMode: Bool
    public let added: Bool
    public var id: String { serial }
}

public struct SlicerPrinterProfile: Codable, Hashable, Identifiable, Sendable {
    public let name: String
    public let vendor: String
    public let user: Bool
    public var id: String { vendor + name }
}

/// The editable settings of a printer, new or existing.
public struct MachineDraft: Hashable, Identifiable, Sendable {
    public var id: Int?
    public var name = ""
    public var kind = ""
    public var host = ""
    public var serial = ""
    /// Left empty on an existing printer, the server keeps the one it has.
    public var secret = ""
    public var hasSecret = false
    public var printerId: Int?
    public var enabled = true
    public var slicerPrinter = ""
    public var installedFilament = ""
    public var installedColour = ""
    public var plateCycler = false
    public var cyclerGcode = ""
    public var cyclerCoolMinutes = 0
    public var cyclerPlates = 0
    public var nightMode = false
    public var nightStart = "22:00"
    public var nightEnd = "07:00"

    public init(kind: String) {
        self.kind = kind
    }

    public init(discovered p: DiscoveredPrinter) {
        name = p.name
        kind = p.kind
        host = p.host
        serial = p.serial
    }

    public init(machine m: Machine) {
        id = m.id
        name = m.name
        kind = m.kind
        host = m.host ?? ""
        serial = m.serial ?? ""
        hasSecret = m.hasSecret ?? false
        printerId = m.printerId
        enabled = m.enabled
        slicerPrinter = m.slicerPrinter ?? ""
        installedFilament = m.installedFilament ?? ""
        installedColour = m.installedColour ?? ""
        plateCycler = m.plateCycler ?? false
        cyclerGcode = m.cyclerGcode ?? ""
        cyclerCoolMinutes = m.cyclerCoolMinutes ?? 0
        cyclerPlates = m.cyclerPlates ?? 0
        nightMode = m.nightMode ?? false
        nightStart = m.nightStart ?? "22:00"
        nightEnd = m.nightEnd ?? "07:00"
    }

    var json: [String: JSONValue] {
        [
            "name": .string(name), "kind": .string(kind), "host": .string(host), "serial": .string(serial),
            "secret": id != nil && secret.isEmpty ? .null : .string(secret),
            "printer_id": printerId.map { .number(Double($0)) } ?? .null,
            "enabled": .bool(enabled), "slicer_printer": .string(slicerPrinter),
            "installed_filament": .string(installedFilament), "installed_colour": .string(installedColour),
            "plate_cycler": .bool(plateCycler), "cycler_gcode": .string(cyclerGcode),
            "cycler_cool_minutes": .number(Double(cyclerCoolMinutes)), "cycler_plates": .number(Double(cyclerPlates)),
            // Night hours are in this device's time zone.
            "night_mode": .bool(nightMode), "night_start": .string(nightStart), "night_end": .string(nightEnd),
            "night_tz": .string(TimeZone.current.identifier),
        ]
    }
}

public struct PrintJob: Codable, Hashable, Identifiable, Sendable {
    public let id: Int
    public let machineId: Int
    public let machineName: String
    public let modelId: Int?
    public let modelName: String
    public let fileId: Int?
    public let fileName: String
    public let plate: Int
    public let user: String?
    /// Started outside 3DVault, on the printer or in another app. Older servers leave it out.
    public let external: Bool?
    /// queued | uploading | printing | paused | finished | failed | cancelled
    public let state: String
    public let progress: Double
    public let layer: Int?
    public let totalLayers: Int?
    public let remainingS: Int?
    /// The slicer's estimate of how long the print takes, when the file says.
    public let estimateS: Int?
    /// Where estimateS came from: "slicer", "file name" or "guess" (from past prints).
    public let estimateSource: String?
    /// Filament a print should use (waiting or printing) or used (ended), in grams, and its cost.
    public let filamentG: Double?
    public let cost: Double?
    public let currency: String?
    /// Why a waiting print may not work with the loaded spool.
    public let warning: String?
    public let error: String
    /// Help page for the printer error code in `error`, when it names one. Older servers leave it out.
    public let errorUrl: String?
    public let createdAt: Date
    public let startedAt: Date?
    public let finishedAt: Date?

    public var isActive: Bool { ["uploading", "printing", "paused"].contains(state) }
}

public struct SlicedFilament: Codable, Hashable, Sendable {
    public let id: Int
    public let type: String
    public let color: String
    public let usedG: Double
}

public struct SlicedPlate: Codable, Hashable, Sendable, Identifiable {
    public let index: Int
    public let timeS: Int?
    public let weightG: Double?
    public let filaments: [SlicedFilament]
    public var id: Int { index }
}

public struct PrintInfo: Codable, Hashable, Sendable {
    public struct MachineChoice: Codable, Hashable, Sendable, Identifiable {
        public let id: Int
        public let name: String
        public let compatible: Bool
    }

    public let fileId: Int
    /// gcode | bgcode | gcode3mf, or nil when the file must be sliced first.
    public let format: String?
    /// True when the server can slice this file.
    public let sliceable: Bool?
    public let plates: [SlicedPlate]
    public let printTime: String?
    public let filamentG: String?
    public let filamentType: String?
    public let printerModel: String?
    public let machines: [MachineChoice]
}

public struct SlicerProfile: Codable, Hashable, Sendable, Identifiable {
    public let name: String
    public let vendor: String
    public let user: Bool
    public let type: String?
    public var id: String { name }
}

public struct SliceDefaults: Codable, Hashable, Sendable {
    public let layerHeight: Double?
    public let sparseInfillDensity: Double?
    public let wallLoops: Double?
    public let enableSupport: Bool?
    public let supportType: String?
    public let brimType: String?
}

public struct SlicerOptions: Codable, Hashable, Sendable {
    public let printer: String
    public let processes: [SlicerProfile]
    public let filaments: [SlicerProfile]
    public let bedTypes: [String]
    public let defaultProcess: String
    public let defaultFilament: String
    public let defaultBedType: String
    public let defaults: SliceDefaults
}

public struct SliceTask: Codable, Hashable, Sendable, Identifiable {
    public let id: Int
    public let modelId: Int
    /// queued | slicing | done | failed
    public let state: String
    public let error: String
    public let outputFileId: Int?
    public let ahead: Int?
}

public struct ToolpathSummary: Codable, Hashable, Sendable {
    public let layers: Int
    public let z: [Double]
    public let bounds: [Double]?
    public let features: [String]
}

public struct ToolpathLayer: Codable, Hashable, Sendable {
    public struct Path: Codable, Hashable, Sendable {
        /// Index into ToolpathSummary.features.
        public let f: Int
        /// Flat x, y pairs in millimetres.
        public let p: [Double]
    }

    public let index: Int
    public let z: Double
    public let paths: [Path]
}

/// "1h 05m" style duration.
public func formatDuration(_ seconds: Int?) -> String? {
    guard let seconds else { return nil }
    let h = seconds / 3600, m = seconds % 3600 / 60
    return h > 0 ? "\(h)h \(String(format: "%02d", m))m" : "\(m)m"
}

/// When a print should finish: "17:42" today, "07:10 tomorrow", or "07:10 Wed" further out.
public func formatFinishTime(_ end: Date, from now: Date = .now, calendar: Calendar = .current) -> String {
    let time = end.formatted(Date.FormatStyle(date: .omitted, time: .shortened, timeZone: calendar.timeZone))
    if calendar.isDate(end, inSameDayAs: now) { return time }
    if let next = calendar.date(byAdding: .day, value: 1, to: now), calendar.isDate(end, inSameDayAs: next) {
        return "\(time) tomorrow"
    }
    return "\(time) \(end.formatted(Date.FormatStyle(timeZone: calendar.timeZone).weekday(.abbreviated)))"
}

// MARK: - Printing API

extension APIClient {
    public func machines() async throws -> [Machine] { try await get("machines") }
    public func machine(_ id: Int) async throws -> Machine { try await get("machines/\(id)") }

    // Printer setup. Everything that changes something is for admins, and the server checks.
    public func machineKinds() async throws -> [MachineKind] { try await get("machine-kinds") }

    /// The server listens for printers announcing themselves, which takes a few seconds.
    public func discoverMachines() async throws -> [DiscoveredPrinter] {
        try await decode(send("machines/discover", method: "POST"))
    }

    @discardableResult
    public func saveMachine(_ draft: MachineDraft) async throws -> Machine {
        if let id = draft.id {
            return try await decode(send("machines/\(id)", method: "PATCH", json: draft.json))
        }
        return try await decode(send("machines", method: "POST", json: draft.json))
    }

    public func deleteMachine(_ id: Int) async throws { _ = try await send("machines/\(id)", method: "DELETE") }

    public func slicerAvailable() async throws -> Bool {
        struct Out: Decodable { let available: Bool }
        let out: Out = try await get("slicer")
        return out.available
    }

    public func slicerPrinters(query: String) async throws -> [SlicerPrinterProfile] {
        try await get("slicer/printers", query: [.init(name: "q", value: query), .init(name: "limit", value: "30")])
    }

    public func slicerFilaments(printer: String) async throws -> [SlicerProfile] {
        try await get("slicer/filaments", query: [.init(name: "printer", value: printer)])
    }

    /// Returns the names of the presets imported.
    public func importSlicerPresets(_ files: [URL]) async throws -> [String] {
        struct Out: Decodable { let imported: [String] }
        let body = try MultipartBody(files: files.map { ("files", $0) }, fields: [])
        let out: Out = try decode(await upload("slicer/import", body: body))
        return out.imported
    }

    /// A long-lived token, such as a slicer's API key. The server only shows it this once.
    public func createToken(name: String) async throws -> String {
        struct Out: Decodable { let token: String }
        let out: Out = try decode(await send("tokens", method: "POST", query: [.init(name: "name", value: name)]))
        return out.token
    }

    public func printInfo(fileId: Int) async throws -> PrintInfo { try await get("files/\(fileId)/print-info") }

    @discardableResult
    public func print(fileId: Int, machineId: Int, plate: Int, amsMapping: [Int] = []) async throws -> PrintJob {
        try await decode(send("jobs", method: "POST", json: [
            "file_id": .number(Double(fileId)), "machine_id": .number(Double(machineId)),
            "plate": .number(Double(plate)), "ams_mapping": .array(amsMapping.map { .number(Double($0)) }),
        ]))
    }

    public func printJob(_ id: Int) async throws -> PrintJob { try await get("jobs/\(id)") }

    /// `mine` limits the list to prints sent by the signed-in person; with `external`, prints
    /// started outside 3DVault are included too.
    public func printJobs(machineId: Int? = nil, modelId: Int? = nil, active: Bool = false, mine: Bool = false, external: Bool = false) async throws -> [PrintJob] {
        var q: [URLQueryItem] = []
        if mine { q.append(.init(name: "mine", value: "true")) }
        if external { q.append(.init(name: "external", value: "true")) }
        if let machineId { q.append(.init(name: "machine_id", value: String(machineId))) }
        if let modelId { q.append(.init(name: "model_id", value: String(modelId))) }
        if active { q.append(.init(name: "active", value: "true")) }
        return try await get("jobs", query: q)
    }

    @discardableResult
    public func cancelJob(_ id: Int) async throws -> PrintJob { try await decode(send("jobs/\(id)/cancel", method: "POST")) }

    /// Queues a failed or cancelled print again on the same printer. Returns the new job.
    @discardableResult
    public func retryJob(_ id: Int) async throws -> PrintJob { try await decode(send("jobs/\(id)/retry", method: "POST")) }

    /// Sets the order of a printer's waiting jobs. `jobIds` must list every waiting job once.
    /// Change the name a print is shown under.
    public func renameJob(_ id: Int, name: String) async throws {
        _ = try await send("jobs/\(id)/name", method: "PUT", json: ["name": .string(name)])
    }

    public func reorderQueue(machine: Int, jobIds: [Int]) async throws {
        _ = try await send("machines/\(machine)/queue", method: "PUT", json: ["job_ids": .array(jobIds.map { .number(Double($0)) })])
    }

    /// pause | resume | cancel
    public func control(machine: Int, _ action: String) async throws {
        _ = try await send("machines/\(machine)/\(action)", method: "POST")
    }

    /// Turn the printer's light on or off. Only for printers whose status reports `light`.
    /// Set the print speed level of a print under way: 1 silent to 4 ludicrous.
    public func setSpeed(machine: Int, level: Int) async throws {
        _ = try await send("machines/\(machine)/speed", method: "PUT", json: ["level": .number(Double(level))])
    }

    public func setLight(machine: Int, on: Bool) async throws {
        _ = try await send("machines/\(machine)/light", method: "PUT", json: ["on": .bool(on)])
    }

    /// Set how many fresh plates are loaded in the printer's plate cycler.
    @discardableResult
    public func setCyclerPlates(machine: Int, loaded: Int) async throws -> Machine {
        try await decode(send("machines/\(machine)/cycler-plates", method: "PUT", json: ["loaded": .number(Double(loaded))]))
    }

    public func plateCyclers() async throws -> [PlateCyclerPreset] { try await get("plate-cyclers") }

    /// Spools in the library: those in use, or with finished the used-up ones too.
    public func spools(finished: Bool = false) async throws -> [Spool] {
        try await get("spools", query: finished ? [URLQueryItem(name: "finished", value: "true")] : [])
    }

    /// Add a spool to the library, or save changes to one (draft.id set).
    @discardableResult
    public func saveSpool(_ draft: SpoolDraft, finished: Bool? = nil) async throws -> Spool {
        var body = draft.json
        if let finished { body["finished"] = .bool(finished) }
        if let id = draft.id { return try await decode(send("spools/\(id)", method: "PATCH", json: body)) }
        return try await decode(send("spools", method: "POST", json: body))
    }

    public func deleteSpool(_ id: Int) async throws { _ = try await send("spools/\(id)", method: "DELETE") }

    /// Load a spool from the library on a printer, or take it off with nil. With a slot, in
    /// that AMS slot; without, on the printer's own holder.
    @discardableResult
    public func loadSpool(machine: Int, spool: Int?, slot: Int? = nil) async throws -> Machine {
        if let spool {
            var body: [String: JSONValue] = ["spool_id": .number(Double(spool))]
            if let slot { body["slot"] = .number(Double(slot)) }
            return try await decode(send("machines/\(machine)/spool", method: "PUT", json: body))
        }
        let query = slot.map { [URLQueryItem(name: "slot", value: String($0))] } ?? []
        return try await decode(send("machines/\(machine)/spool", method: "DELETE", query: query))
    }

    /// Turns a Home Assistant switch on or off. A power switch answers 409 while the printer
    /// is printing, unless forced.
    /// Turn the printer's power switches off once the current print ends, even with prints queued.
    public func setPowerOffAfter(_ machineId: Int, _ on: Bool) async throws {
        _ = try await send("machines/\(machineId)/power-off-after", method: "PUT", json: ["on": .bool(on)])
    }

    public func setSwitch(_ id: Int, on: Bool, force: Bool = false) async throws {
        _ = try await send("switches/\(id)/state", method: "PUT", json: ["on": .bool(on), "force": .bool(force)])
    }

    public func spoolCurrency() async throws -> String {
        struct Out: Decodable { let currency: String }
        let out: Out = try await get("spool-settings")
        return out.currency
    }

    @discardableResult
    public func setSpoolCurrency(_ code: String) async throws -> String {
        struct Out: Decodable { let currency: String }
        let out: Out = try await decode(send("spool-settings", method: "PUT", json: ["currency": .string(code)]))
        return out.currency
    }

    @discardableResult
    public func bedCleared(machine: Int) async throws -> Machine {
        try await decode(send("machines/\(machine)/bed-cleared", method: "POST"))
    }

    /// Uploads a G-code file or sliced 3MF and adds it to this printer's queue.
    /// Returns how many plates the file holds; the first one is queued.
    @discardableResult
    public func queueFile(machine: Int, file: URL) async throws -> Int {
        struct Out: Decodable { let plates: Int }
        let body = try MultipartBody(files: [("file", file)], fields: [])
        let out: Out = try await decode(upload("machines/\(machine)/queue-file", body: body))
        return out.plates
    }

    public func cameraURL(machine: Int) -> URL { url("machines/\(machine)/camera") }
    public func cameraFrameURL(camera: Int) -> URL { url("cameras/\(camera)/frame") }

    // Network cameras. Changing them is for admins, and the server checks.
    public func machineCameras(machine: Int) async throws -> [CameraConfig] { try await get("machines/\(machine)/cameras") }

    @discardableResult
    public func saveCamera(_ draft: CameraDraft, machine: Int) async throws -> CameraConfig {
        if let id = draft.id {
            return try await decode(send("cameras/\(id)", method: "PATCH", json: draft.json))
        }
        return try await decode(send("machines/\(machine)/cameras", method: "POST", json: draft.json))
    }

    public func deleteCamera(_ id: Int) async throws { _ = try await send("cameras/\(id)", method: "DELETE") }

    /// USB cameras on the server's machine. Older servers don't have the list.
    public func cameraDevices() async throws -> [CameraDevice] { try await get("cameras/devices") }

    /// One picture from settings that may not be saved yet, as JPEG data.
    public func testCamera(_ draft: CameraDraft) async throws -> Data {
        var body = draft.json
        body["camera_id"] = draft.id.map { .number(Double($0)) } ?? .null
        return try await send("cameras/test", method: "POST", json: body)
    }

    public func slicerOptions(machineId: Int) async throws -> SlicerOptions {
        try await get("slicer/options", query: [.init(name: "machine_id", value: String(machineId))])
    }

    public func slice(fileIds: [Int], machineId: Int, process: String, filaments: [String], overrides: [String: JSONValue]) async throws -> SliceTask {
        try await decode(send("slices", method: "POST", json: [
            "file_ids": .array(fileIds.map { .number(Double($0)) }), "machine_id": .number(Double(machineId)),
            "process": .string(process), "filaments": .array(filaments.map(JSONValue.string)), "overrides": .object(overrides),
        ]))
    }

    public func sliceTask(_ id: Int) async throws -> SliceTask { try await get("slices/\(id)") }

    public func toolpaths(fileId: Int, plate: Int) async throws -> ToolpathSummary {
        try await get("files/\(fileId)/toolpaths", query: [.init(name: "plate", value: String(plate))])
    }

    public func toolpathLayer(fileId: Int, plate: Int, index: Int) async throws -> ToolpathLayer {
        try await get("files/\(fileId)/toolpaths/\(index)", query: [.init(name: "plate", value: String(plate))])
    }
}

/// A spool in the spool library.
public struct Spool: Codable, Hashable, Identifiable, Sendable {
    public let id: Int
    public let brand: String
    public let material: String
    public let name: String
    public let colour: String
    public let diameter: Double
    public let weightG: Double
    public let leftG: Double
    public let emptyWeightG: Double
    public let price: Double
    public let costPerKg: Double?
    public let currency: String
    public let notes: String
    public let createdAt: Date
    public let finishedAt: Date?
    public let machineId: Int?
    public let machineName: String?
    /// The AMS slot it's loaded in, or nil for the printer's own holder. Older servers leave it out.
    public let slot: Int?
    public let prints: Int
    public let spent: Double
    /// The owner's own name for it. Older servers leave it out.
    public let nickname: String?

    /// The nickname, else "Bambu Lab Basic Blue", or the material when it has no name.
    public var title: String {
        if let nickname, !nickname.isEmpty { return nickname }
        return [brand, name.isEmpty ? material : name].filter { !$0.isEmpty }.joined(separator: " ")
    }
    /// Where it's loaded, such as "A1 · Slot 2", or nil when it isn't.
    public var whereLoaded: String? {
        guard let machineName else { return nil }
        return slot.map { "\(machineName) · \(amsSlotLabel($0))" } ?? machineName
    }
}

/// A spool being added to the library or edited.
public struct SpoolDraft: Hashable, Sendable {
    public var id: Int?
    public var brand = ""
    public var material = "PLA"
    public var name = ""
    public var nickname = ""
    public var colour = ""
    public var diameter = 1.75
    public var weightG = 1000.0
    /// nil for a new spool, which starts full.
    public var leftG: Double?
    public var emptyWeightG = 0.0
    public var price = 0.0
    public var notes = ""

    public init() {}

    /// Edit a spool, or with copy start a new one like it.
    public init(spool s: Spool, copy: Bool = false) {
        id = copy ? nil : s.id
        brand = s.brand; material = s.material; name = s.name; colour = s.colour; diameter = s.diameter
        nickname = copy ? "" : (s.nickname ?? "")
        weightG = s.weightG; emptyWeightG = s.emptyWeightG; price = s.price
        leftG = copy ? nil : s.leftG
        notes = copy ? "" : s.notes
    }

    var json: [String: JSONValue] {
        var out: [String: JSONValue] = [
            "brand": .string(brand), "material": .string(material), "name": .string(name), "nickname": .string(nickname), "colour": .string(colour),
            "diameter": .number(diameter), "weight_g": .number(weightG), "empty_weight_g": .number(emptyWeightG),
            "price": .number(price), "notes": .string(notes),
        ]
        if let leftG { out["left_g"] = .number(leftG) }
        return out
    }
}

public let spoolMaterials = ["PLA", "PLA+", "PETG", "ABS", "ASA", "TPU", "PA", "PC", "PVA", "HIPS"]

/// An amount in the server's currency, such as "£1.24".
public func formatMoney(_ value: Double?, _ currency: String?) -> String? {
    guard let value else { return nil }
    return value.formatted(.currency(code: currency ?? "GBP"))
}

/// An OrcaSlicer preset shared between OrcaSlicers by the 3DVault plugin.
public struct SharedPreset: Codable, Hashable, Identifiable, Sendable {
    public let kind: String  // machine | process | filament
    public let name: String
    public let inherits: String?
    public let deleted: Bool
    public let updatedAt: Double
    public let updatedBy: String
    public var id: String { "\(kind)/\(name)" }
    public var updated: Date { Date(timeIntervalSince1970: updatedAt) }
}

extension APIClient {
    public func sharedPresets() async throws -> [SharedPreset] { try await get("slicer-sync/presets") }

    /// The preset's settings, as OrcaSlicer saved them.
    public func sharedPresetSettings(_ p: SharedPreset) async throws -> [String: JSONValue] {
        struct Out: Decodable { let content: [String: JSONValue]? }
        let out: Out = try await get("slicer-sync/presets/\(p.kind)/\(p.name)")
        return out.content ?? [:]
    }

    /// Removes it here and, at their next share, from every OrcaSlicer that shares presets.
    public func deleteSharedPreset(_ p: SharedPreset) async throws {
        _ = try await send("slicer-sync/presets/\(p.kind)/\(p.name)", method: "DELETE")
    }
}
