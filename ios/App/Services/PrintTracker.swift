import ActivityKit
import BackgroundTasks
import UIKit
import UserNotifications
import VaultKit
import WidgetKit

/// Follows this person's prints on the device itself, with no push service:
/// - one Live Activity with a row per print, that counts down to the estimated finish on its own, corrected
///   whenever the app gets to check the server;
/// - a local notification scheduled for the estimated finish time;
/// - a notification as soon as the app sees a print has finished or failed;
/// - background refresh, so iOS can let the app check now and then while closed.
@MainActor
final class PrintTracker: NSObject, UNUserNotificationCenterDelegate {
    static let shared = PrintTracker()
    static let refreshTask = "com.3dvault.mac.refresh"

    private weak var state: AppState?
    private let notifiedKey = "printTracker.notified"
    /// Also follow prints started on the printer or in another app. On by default.
    static let followExternalKey = "printTracker.followExternal"
    private var followExternal: Bool { UserDefaults.standard.object(forKey: Self.followExternalKey) as? Bool ?? true }

    /// A notification tapped before the app had signed in, opened once it has.
    private var openPrintersPending = false

    /// Set as the notification delegate at launch, so a tap that launched the app isn't missed.
    func listen() {
        UNUserNotificationCenter.current().delegate = self
    }

    func start(state: AppState) {
        self.state = state
        UNUserNotificationCenter.current().delegate = self
        if openPrintersPending {
            openPrintersPending = false
            state.openPrinters = true
        }
        Task { _ = try? await UNUserNotificationCenter.current().requestAuthorization(options: [.alert, .sound]) }
    }

    func signedOut() async {
        for activity in Activity<PrintersActivityAttributes>.activities {
            await activity.end(nil, dismissalPolicy: .immediate)
        }
        for activity in Activity<PrintActivityAttributes>.activities {
            await activity.end(nil, dismissalPolicy: .immediate)
        }
        UNUserNotificationCenter.current().removeAllPendingNotificationRequests()
        PrintAlarms.shared.removeAll()
    }

    private var client: APIClient? { state?.client ?? SharedConfig.client() }

    /// A print was just sent from this device.
    func track(_ job: PrintJob) {
        Task {
            await apply(running: [job], ended: [], keepOthers: true)
            await sync()
        }
    }

    /// The live activity, if one is showing.
    private var activity: Activity<PrintersActivityAttributes>? { Activity<PrintersActivityAttributes>.activities.first }

    /// Check the server for this person's prints and bring the activity and notifications up to date.
    func sync() async {
        guard let client else { return }
        // Activities from before prints shared one activity.
        for old in Activity<PrintActivityAttributes>.activities { await old.end(nil, dismissalPolicy: .immediate) }
        guard let active = try? await client.printJobs(active: true, mine: true, external: followExternal) else { return }
        let running = active.filter { $0.state != "queued" }
        // Prints the activity shows as running that aren't any more: find out how they ended.
        var ended: [PrintJob] = []
        for e in activity?.content.state.prints ?? [] where e.isRunning && !running.contains(where: { $0.id == e.jobId }) {
            if let job = try? await client.printJob(e.jobId) { ended.append(job) }
        }
        await apply(running: running, ended: ended)
        await PrintAlarms.shared.sync(client: client)
        scheduleRefresh()
        // Fresh camera picture and progress for the printer widget. Reloads asked for while the
        // app is open don't count against the widget's daily refresh budget.
        if UIApplication.shared.applicationState == .active || !running.isEmpty {
            WidgetCenter.shared.reloadTimelines(ofKind: "PrinterWidget")
        }
    }

    /// How long a finished or failed print stays in the activity while other prints carry on.
    private static let keepEnded: TimeInterval = 30 * 60

    private func apply(running: [PrintJob], ended: [PrintJob], keepOthers: Bool = false) async {
        let now = Date()
        let previous = activity?.content.state.prints ?? []
        var entries: [PrintersActivityAttributes.Entry] = running.map { entry($0) }
        for job in ended {
            var e = entry(job)
            e.endedAt = now
            entries.append(e)
            await notifyEnded(job)
        }
        // Rows that ended earlier, kept for a while.
        for e in previous where !e.isRunning && !entries.contains(where: { $0.jobId == e.jobId }) {
            if let at = e.endedAt, now.timeIntervalSince(at) < Self.keepEnded { entries.append(e) }
        }
        // Just sent from this device: the other prints shown stay as they are until the next check.
        if keepOthers {
            for e in previous where e.isRunning && !entries.contains(where: { $0.jobId == e.jobId }) { entries.append(e) }
        }
        entries = Self.order(entries)
        for job in running { scheduleETA(job, at: entry(job).endDate) }

        let state = PrintersActivityAttributes.ContentState(prints: Array(entries.prefix(4)))
        let stale = entries.compactMap(\.endDate).min()?.addingTimeInterval(600)
        if let activity {
            if entries.contains(where: \.isRunning) {
                await activity.update(.init(state: state, staleDate: stale))
            } else {
                // Nothing printing any more: leave the last word on the Lock Screen for a few hours.
                await activity.end(.init(state: state, staleDate: nil), dismissalPolicy: .after(now.addingTimeInterval(3 * 3600)))
            }
        } else if entries.contains(where: \.isRunning), ActivityAuthorizationInfo().areActivitiesEnabled {
            _ = try? Activity.request(attributes: PrintersActivityAttributes(), content: .init(state: state, staleDate: stale))
        }
    }

    /// Prints that need someone first (failed, paused, finished and waiting for the bed to be
    /// cleared), then the rest by which finishes soonest.
    static func order(_ entries: [PrintersActivityAttributes.Entry]) -> [PrintersActivityAttributes.Entry] {
        func rank(_ e: PrintersActivityAttributes.Entry) -> Int {
            switch e.state {
            case "failed": 0
            case "paused": 1
            case "finished": 2
            case "printing", "uploading": 3
            default: 4
            }
        }
        return entries.sorted {
            if rank($0) != rank($1) { return rank($0) < rank($1) }
            return ($0.endDate ?? .distantFuture) < ($1.endDate ?? .distantFuture)
        }
    }

    private func entry(_ job: PrintJob) -> PrintersActivityAttributes.Entry {
        let now = Date()
        var end: Date?
        var start: Date?
        if job.state == "printing", let r = job.remainingS, r > 0 {
            end = now.addingTimeInterval(TimeInterval(r))
            // Back-date the start so a timer-driven progress bar begins at the real progress.
            let p = max(min(job.progress / 100, 0.99), 0)
            start = now.addingTimeInterval(-TimeInterval(r) * p / max(1 - p, 0.01))
        }
        return .init(jobId: job.id, modelId: job.modelId ?? 0, modelName: job.modelName, printerName: job.machineName,
                     state: job.state, progress: job.progress, layer: job.layer, totalLayers: job.totalLayers,
                     error: job.error.isEmpty ? nil : job.error, startDate: start, endDate: end)
    }

    /// One notification per print as it ends, so it's clear which printer needs someone.
    private func notifyEnded(_ job: PrintJob) async {
        UNUserNotificationCenter.current().removePendingNotificationRequests(withIdentifiers: ["job-\(job.id)-eta"])
        guard ["finished", "failed"].contains(job.state), !alreadyNotified(job.id) else { return }
        let n = UNMutableNotificationContent()
        n.title = job.state == "finished" ? "Print finished" : "Print failed"
        n.body = job.state == "finished"
            ? "\(job.modelName) is done on \(job.machineName). Clear the bed for the next print."
            : "\(job.modelName) stopped on \(job.machineName). \(job.error)"
        n.sound = .default
        n.userInfo = ["modelId": job.modelId ?? 0, "machineId": job.machineId]
        n.threadIdentifier = "printer-\(job.machineId)"
        try? await UNUserNotificationCenter.current().add(UNNotificationRequest(identifier: "job-\(job.id)-end", content: n, trigger: nil))
        markNotified(job.id)
    }

    /// "Should be finished about now", replaced each time the estimate changes.
    private func scheduleETA(_ job: PrintJob, at date: Date?) {
        let id = "job-\(job.id)-eta"
        let center = UNUserNotificationCenter.current()
        center.removePendingNotificationRequests(withIdentifiers: [id])
        guard let date, date.timeIntervalSinceNow > 60 else { return }
        let n = UNMutableNotificationContent()
        n.title = "Print should be finished"
        n.body = "\(job.modelName) on \(job.machineName) should be done about now. Open 3DVault to check."
        n.sound = .default
        n.userInfo = ["modelId": job.modelId ?? 0, "machineId": job.machineId]
        n.threadIdentifier = "printer-\(job.machineId)"
        let trigger = UNTimeIntervalNotificationTrigger(timeInterval: date.timeIntervalSinceNow, repeats: false)
        center.add(UNNotificationRequest(identifier: id, content: n, trigger: trigger))
    }

    private func alreadyNotified(_ id: Int) -> Bool {
        (UserDefaults.standard.array(forKey: notifiedKey) as? [Int] ?? []).contains(id)
    }

    private func markNotified(_ id: Int) {
        var ids = UserDefaults.standard.array(forKey: notifiedKey) as? [Int] ?? []
        ids.append(id)
        UserDefaults.standard.set(Array(ids.suffix(200)), forKey: notifiedKey)
    }

    /// Ask iOS to wake the app to check again while prints are running. iOS decides when.
    func scheduleRefresh() {
        guard activity?.content.state.prints.contains(where: \.isRunning) == true else { return }
        let request = BGAppRefreshTaskRequest(identifier: Self.refreshTask)
        request.earliestBeginDate = Date(timeIntervalSinceNow: 10 * 60)
        try? BGTaskScheduler.shared.submit(request)
    }

    #if DEBUG
    /// Simulator testing: VAULT_TEST_ACTIVITY=1 shows two pretend prints, VAULT_TEST_ACTIVITY=one
    /// just one.
    func testActivity() {
        guard let mode = ProcessInfo.processInfo.environment["VAULT_TEST_ACTIVITY"] else { return }
        let now = Date.now
        var prints: [PrintersActivityAttributes.Entry] = [
            .init(jobId: -1, modelId: 0, modelName: "3DBenchy", printerName: "A1 mini", state: "printing", progress: 42,
                  layer: 63, totalLayers: 150, startDate: now.addingTimeInterval(-1430), endDate: now.addingTimeInterval(1980)),
        ]
        if mode != "one" {
            prints.append(.init(jobId: -2, modelId: 0, modelName: "Cable clips", printerName: "A1", state: "printing", progress: 71,
                                layer: 88, totalLayers: 120, startDate: now.addingTimeInterval(-9000), endDate: now.addingTimeInterval(3700)))
        }
        if mode == "paused" {
            prints[1].state = "paused"
        }
        let state = PrintersActivityAttributes.ContentState(prints: Self.order(prints))
        _ = try? Activity.request(attributes: PrintersActivityAttributes(), content: .init(state: state, staleDate: nil))
    }
    #endif

    // MARK: UNUserNotificationCenterDelegate

    // The completion handler forms, called back on the main thread. The async forms are
    // called on a background thread and finish there, which UIKit aborts the app for when
    // a notification is tapped.
    nonisolated func userNotificationCenter(
        _ center: UNUserNotificationCenter, willPresent notification: UNNotification,
        withCompletionHandler completionHandler: @escaping (UNNotificationPresentationOptions) -> Void
    ) {
        completionHandler([.banner, .sound])
    }

    nonisolated func userNotificationCenter(
        _ center: UNUserNotificationCenter, didReceive response: UNNotificationResponse,
        withCompletionHandler completionHandler: @escaping () -> Void
    ) {
        // Every notification the app posts is about a print, so a tap opens the printers.
        nonisolated(unsafe) let done = completionHandler
        DispatchQueue.main.async {
            MainActor.assumeIsolated {
                if let state = self.state { state.openPrinters = true } else { self.openPrintersPending = true }
            }
            done()
        }
    }
}
