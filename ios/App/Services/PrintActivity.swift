import ActivityKit
import Foundation

/// The one Live Activity for this person's prints, shared by the app and the widget extension.
/// It holds a row per print, so two printers running at once share one Lock Screen card and
/// one Dynamic Island, rather than two activities that iOS squeezes down to bare icons.
/// The app updates it whenever it gets to check the server; there is no push service.
struct PrintersActivityAttributes: ActivityAttributes {
    struct ContentState: Codable, Hashable {
        /// Most urgent first: see PrintTracker.order.
        var prints: [Entry]
    }

    struct Entry: Codable, Hashable, Identifiable {
        var jobId: Int
        var modelId: Int
        var modelName: String
        var printerName: String
        /// uploading | printing | paused | finished | failed | cancelled
        var state: String
        var progress: Double
        var layer: Int?
        var totalLayers: Int?
        var error: String?
        /// Estimated start and end of printing, so the activity can count down by itself.
        var startDate: Date?
        var endDate: Date?
        /// When the app saw the print end. Ended rows stay a while next to prints still running.
        var endedAt: Date?

        var id: Int { jobId }
        var isRunning: Bool { ["uploading", "printing", "paused"].contains(state) }
    }
}

/// The activity older versions started, one per print. Only kept so they can be ended.
struct PrintActivityAttributes: ActivityAttributes {
    struct ContentState: Codable, Hashable {
        var state: String
        var progress: Double
        var remainingS: Int?
        var layer: Int?
        var totalLayers: Int?
        var error: String?
        var startDate: Date?
        var endDate: Date?
    }

    var jobId: Int
    var modelId: Int
    var modelName: String
    var printerName: String
}
