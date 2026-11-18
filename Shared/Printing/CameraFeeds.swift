import SwiftUI
import VaultKit

/// A camera to watch: the printer's own, or a network camera added to it.
struct CameraFeed: Identifiable, Hashable {
    let id: String
    let name: String
    /// The printer's own camera, which is slow to give pictures and so is asked less often.
    let isPrinter: Bool
    let fps: Int
    private let machineId: Int
    private let cameraId: Int?

    static func printer(_ machineId: Int) -> CameraFeed {
        CameraFeed(id: "printer", name: "Printer", isPrinter: true, fps: 2, machineId: machineId, cameraId: nil)
    }

    static func network(_ c: MachineCamera, machineId: Int) -> CameraFeed {
        CameraFeed(id: "camera-\(c.id)", name: c.name, isPrinter: false, fps: max(c.fps, 1), machineId: machineId, cameraId: c.id)
    }

    func url(_ client: APIClient) -> URL {
        if let cameraId { return client.cameraFrameURL(camera: cameraId) }
        return client.cameraURL(machine: machineId)
    }

    /// Time between pictures. The printer's camera is shown less often on the printer card.
    func interval(fullScreen: Bool) -> Duration {
        if isPrinter { return fullScreen ? .milliseconds(500) : .seconds(3) }
        return .milliseconds(1000 / fps)
    }
}

extension Machine {
    var cameraFeeds: [CameraFeed] {
        var feeds: [CameraFeed] = []
        if hasCamera && enabled && status.state != "offline" { feeds.append(.printer(id)) }
        feeds += (cameras ?? []).map { .network($0, machineId: id) }
        return feeds
    }
}

/// The key the chosen camera is kept under, so the card and full screen show the same one.
func cameraFeedKey(_ machineId: Int) -> String { "camera-feed-\(machineId)" }

/// Pictures from a camera, each asked for once the last has arrived so it can't outrun the camera.
struct CameraPictures: ViewModifier {
    @Environment(AppState.self) private var state
    let feed: CameraFeed?
    let fullScreen: Bool
    @Binding var image: PlatformImage?
    @Binding var failed: Bool

    func body(content: Content) -> some View {
        content.task(id: feed) {
            guard let feed else { return }
            image = nil
            failed = false
            while !Task.isCancelled {
                let started = ContinuousClock.now
                if let client = state.client, let data = try? await client.data(from: feed.url(client)),
                   let picture = PlatformImage(data: data) {
                    image = picture
                    failed = false
                } else if !Task.isCancelled {
                    failed = true
                    try? await Task.sleep(for: .seconds(3))
                    continue
                }
                let wait = feed.interval(fullScreen: fullScreen) - (ContinuousClock.now - started)
                if wait > .zero { try? await Task.sleep(for: wait) }
            }
        }
    }
}

extension View {
    func cameraPictures(_ feed: CameraFeed?, fullScreen: Bool, image: Binding<PlatformImage?>, failed: Binding<Bool>) -> some View {
        modifier(CameraPictures(feed: feed, fullScreen: fullScreen, image: image, failed: failed))
    }
}

/// Switch between a printer's cameras. Hidden when there's only one.
struct CameraFeedPicker: View {
    let feeds: [CameraFeed]
    @Binding var selection: String
    var large = false

    var body: some View {
        if feeds.count > 1 {
            let current = feeds.first { $0.id == selection } ?? feeds[0]
            Menu {
                Picker("Camera", selection: $selection) {
                    ForEach(feeds) { f in
                        Label(f.name, systemImage: f.isPrinter ? "printer" : "video").tag(f.id)
                    }
                }
                .pickerStyle(.inline)
                .labelsHidden()
            } label: {
                Label(current.name, systemImage: "video")
                    .font(large ? .headline : .caption.weight(.semibold))
                    .padding(.horizontal, large ? 14 : 10)
                    .padding(.vertical, large ? 10 : 6)
                    .background(.ultraThinMaterial, in: Capsule())
            }
            .menuStyle(.button)
            .buttonStyle(.plain)
            .fixedSize()
            .help("Choose which camera to show")
            .accessibilityLabel("Camera: \(current.name)")
        }
    }
}
