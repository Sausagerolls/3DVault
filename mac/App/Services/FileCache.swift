import AppKit
import UniformTypeIdentifiers
import VaultKit

/// Local copies of model files, used for "Open in slicer", drag-out and offline pins.
@MainActor
final class FileCache {
    var client: APIClient?
    let cacheDir = FileManager.default.urls(for: .cachesDirectory, in: .userDomainMask)[0].appending(path: "3DVault/files")
    var pinnedDir: URL { PinStore.root }

    /// Returns a local URL for the file, downloading it if needed. Files are keyed by hash so
    /// renamed or re-uploaded copies reuse the same download.
    func local(_ file: VaultFile, modelId: Int) async throws -> URL {
        let pinned = pinnedDir.appending(path: "\(modelId)/files/\(file.relPath)")
        if FileManager.default.fileExists(atPath: pinned.path) { return pinned }
        let dest = cacheDir.appending(path: "\(file.sha256.prefix(16))/\(file.name)")
        if FileManager.default.fileExists(atPath: dest.path) { return dest }
        guard let client else { throw URLError(.notConnectedToInternet) }
        try await client.download(client.fileDownloadURL(file.id), to: dest)
        return dest
    }

    func localZip(model: ModelDetail) async throws -> URL {
        let dest = cacheDir.appending(path: "zips/\(client?.cacheNamespace ?? "none")/\(model.id)-\(Int(model.updatedAt.timeIntervalSince1970))/\(model.slug).zip")
        if FileManager.default.fileExists(atPath: dest.path) { return dest }
        guard let client else { throw URLError(.notConnectedToInternet) }
        try await client.download(client.modelZipURL(model.id), to: dest)
        return dest
    }

    /// The local copy if it is already on this Mac, without downloading.
    func cached(_ file: VaultFile, modelId: Int) -> URL? {
        let pinned = pinnedDir.appending(path: "\(modelId)/files/\(file.relPath)")
        if FileManager.default.fileExists(atPath: pinned.path) { return pinned }
        let dest = cacheDir.appending(path: "\(file.sha256.prefix(16))/\(file.name)")
        return FileManager.default.fileExists(atPath: dest.path) ? dest : nil
    }

    /// Files fetched ahead of a drag, by model: the file a dragged model hands over.
    private(set) var dragReady: [Int: URL] = [:]
    private var fetching: Set<String> = []
    /// Bigger files are only fetched when they are dropped, not ahead of a drag.
    private let prefetchLimit = 300 * 1024 * 1024

    /// Download a file ahead of a drag. Slicers built on wxWidgets or Qt (Bambu Studio,
    /// OrcaSlicer, PrusaSlicer) only take a drop of a file already on disk, not one Finder would
    /// download as it lands, so the copy needs to be here before the drag starts.
    func prefetch(_ file: VaultFile, modelId: Int) async -> URL? {
        if let url = cached(file, modelId: modelId) { return url }
        let key = "\(modelId)/\(file.id)"
        guard file.size <= prefetchLimit, !fetching.contains(key) else { return nil }
        fetching.insert(key)
        defer { fetching.remove(key) }
        return try? await local(file, modelId: modelId)
    }

    /// Fetch the file a dragged model hands over (see LibraryGrid) ahead of the drag.
    func prefetchModel(_ modelId: Int, detail: () async throws -> ModelDetail) async {
        if let url = dragReady[modelId], FileManager.default.fileExists(atPath: url.path) { return }
        guard let m = try? await detail(), let f = Slicer.filesToOpen(m).first,
              let url = await prefetch(f, modelId: modelId) else { return }
        dragReady[modelId] = url
    }

    /// A drag of a file already on this Mac: a real file, which any app takes.
    func dragProvider(local url: URL) -> NSItemProvider? {
        guard let provider = NSItemProvider(contentsOf: url) else { return nil }
        provider.suggestedName = url.lastPathComponent
        return provider
    }

    /// Item provider for a file: the real file if it's here, else one that downloads when the drop
    /// lands, which Finder and the Desktop take.
    func dragProvider(_ file: VaultFile, modelId: Int) -> NSItemProvider {
        if let url = cached(file, modelId: modelId), let provider = dragProvider(local: url) { return provider }
        let provider = NSItemProvider()
        provider.suggestedName = file.name
        let type = UTType(filenameExtension: file.ext) ?? .data
        provider.registerFileRepresentation(forTypeIdentifier: type.identifier, fileOptions: [], visibility: .all) { completion in
            Task { @MainActor in
                do { completion(try await self.local(file, modelId: modelId), false, nil) }
                catch { completion(nil, false, error) }
            }
            return nil
        }
        return provider
    }

    var size: Int {
        guard let e = FileManager.default.enumerator(at: cacheDir, includingPropertiesForKeys: [.fileSizeKey]) else { return 0 }
        return e.compactMap { ($0 as? URL).flatMap { try? $0.resourceValues(forKeys: [.fileSizeKey]).fileSize } }.reduce(0, +)
    }

    func clear() { try? FileManager.default.removeItem(at: cacheDir) }
}
