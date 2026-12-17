import AppKit
import Darwin
import Foundation
import UpdateKit

enum UpdaterError: LocalizedError {
    case invalidHTTPStatus(Int)
    case downloadFailed(String)
    case extractionFailed(String)

    var errorDescription: String? {
        switch self {
        case .invalidHTTPStatus(let code):
            return "O GitHub retornou HTTP \(code) ao consultar atualizações."
        case .downloadFailed(let msg):
            return msg
        case .extractionFailed(let msg):
            return msg
        }
    }
}

private final class AssetDownloadDelegate: NSObject, URLSessionDownloadDelegate {
    private let onProgress: @Sendable (Double) -> Void
    private var continuation: CheckedContinuation<URL, Error>?

    init(onProgress: @escaping @Sendable (Double) -> Void) {
        self.onProgress = onProgress
    }

    func download(from url: URL) async throws -> URL {
        let config = URLSessionConfiguration.ephemeral
        config.timeoutIntervalForRequest = 30
        config.timeoutIntervalForResource = 600
        let session = URLSession(configuration: config, delegate: self, delegateQueue: nil)
        defer { session.finishTasksAndInvalidate() }

        var request = URLRequest(url: url)
        request.setValue("Assinador-PDF-SerproID/\(AppMetadata.currentVersion)", forHTTPHeaderField: "User-Agent")

        return try await withCheckedThrowingContinuation { cont in
            self.continuation = cont
            let task = session.downloadTask(with: request)
            task.resume()
        }
    }

    func urlSession(
        _ session: URLSession,
        downloadTask: URLSessionDownloadTask,
        didWriteData bytesWritten: Int64,
        totalBytesWritten: Int64,
        totalBytesExpectedToWrite: Int64
    ) {
        guard totalBytesExpectedToWrite > 0 else { return }
        let fraction = min(max(Double(totalBytesWritten) / Double(totalBytesExpectedToWrite), 0.0), 1.0)
        onProgress(fraction)
    }

    func urlSession(_ session: URLSession, downloadTask: URLSessionDownloadTask, didFinishDownloadingTo location: URL) {
        let fm = FileManager.default
        let tempDir = fm.temporaryDirectory.appendingPathComponent("assinador-update-\(UUID().uuidString)", isDirectory: true)
        do {
            try fm.createDirectory(at: tempDir, withIntermediateDirectories: true)
            let suggestedName = downloadTask.response?.suggestedFilename ?? downloadTask.originalRequest?.url?.lastPathComponent ?? "update.zip"
            let destURL = tempDir.appendingPathComponent(suggestedName)
            if fm.fileExists(atPath: destURL.path) {
                try fm.removeItem(at: destURL)
            }
            try fm.moveItem(at: location, to: destURL)
            continuation?.resume(returning: destURL)
            continuation = nil
        } catch {
            continuation?.resume(throwing: error)
            continuation = nil
        }
    }

    func urlSession(_ session: URLSession, task: URLSessionTask, didCompleteWithError error: Error?) {
        guard let error else { return }
        continuation?.resume(throwing: error)
        continuation = nil
    }
}

@MainActor
final class UpdateManager: ObservableObject {
    enum State: Equatable {
        case idle
        case checking
        case upToDate(currentVersion: String)
        case available(GitHubRelease, asset: GitHubReleaseAsset?)
        case downloading(progress: Double, release: GitHubRelease)
        case installing(status: String)
        case error(String)
    }

    private static let autoCheckDefaultsKey = "AssinadorPDFSerproID.autoCheckUpdates"

    @Published var state: State = .idle
    @Published var availableRelease: GitHubRelease?
    @Published var isSheetPresented: Bool = false
    @Published var upToDateAlertMessage: String?
    @Published var autoCheckUpdates: Bool {
        didSet {
            UserDefaults.standard.set(autoCheckUpdates, forKey: Self.autoCheckDefaultsKey)
        }
    }

    private var didRunStartupCheck = false

    init() {
        let defaults = UserDefaults.standard
        if defaults.object(forKey: Self.autoCheckDefaultsKey) == nil {
            defaults.set(true, forKey: Self.autoCheckDefaultsKey)
            self.autoCheckUpdates = true
        } else {
            self.autoCheckUpdates = defaults.bool(forKey: Self.autoCheckDefaultsKey)
        }
    }

    var currentVersion: String {
        AppMetadata.currentVersion
    }

    var canAutoInstallInPlace: Bool {
        let bundleURL = Bundle.main.bundleURL
        guard bundleURL.pathExtension.lowercased() == "app" else {
            return false
        }
        let parentPath = bundleURL.deletingLastPathComponent().path
        return FileManager.default.isWritableFile(atPath: parentPath)
    }

    func checkOnLaunchIfNeeded(isTestMode: Bool) {
        guard !didRunStartupCheck else { return }
        didRunStartupCheck = true
        guard !isTestMode, autoCheckUpdates else { return }

        Task {
            try? await Task.sleep(for: .seconds(1.5))
            await checkForUpdates(manual: false)
        }
    }

    func checkForUpdates(manual: Bool) async {
        switch state {
        case .checking, .downloading, .installing:
            if manual {
                isSheetPresented = true
            }
            return
        default:
            break
        }

        if manual {
            state = .checking
        }

        do {
            let release = try await fetchLatestRelease()
            if let release, !release.draft, !release.prerelease,
               UpdateComparison.isNewer(remoteTag: release.tagName, currentVersion: currentVersion) {
                let asset = UpdateAssetSelector.preferredMacOSAsset(from: release.assets)
                availableRelease = release
                state = .available(release, asset: asset)
                if manual {
                    isSheetPresented = true
                }
            } else {
                availableRelease = nil
                state = .upToDate(currentVersion: currentVersion)
                if manual {
                    let note = release == nil
                        ? "Você já está usando a versão \(currentVersion) (nenhum release publicado no GitHub ainda)."
                        : "Você já está usando a versão mais recente (\(currentVersion))."
                    upToDateAlertMessage = note
                }
            }
        } catch {
            if manual {
                state = .error("Não foi possível verificar atualizações: \(error.localizedDescription)")
                isSheetPresented = true
            } else {
                state = .idle
            }
        }
    }

    func openReleaseInBrowser(_ release: GitHubRelease) {
        NSWorkspace.shared.open(release.htmlUrl)
    }

    func downloadAndInstall(release: GitHubRelease, asset: GitHubReleaseAsset?) {
        guard canAutoInstallInPlace, let asset else {
            openReleaseInBrowser(release)
            return
        }

        state = .downloading(progress: 0.0, release: release)

        Task { [weak self] in
            guard let self else { return }
            do {
                let delegate = AssetDownloadDelegate { [weak self] progress in
                    Task { @MainActor [weak self] in
                        guard let self else { return }
                        if case .downloading(_, let rel) = self.state {
                            self.state = .downloading(progress: progress, release: rel)
                        }
                    }
                }
                let downloadedFile = try await delegate.download(from: asset.browserDownloadUrl)

                state = .installing(status: "Extraindo pacote de atualização...")
                let extractWorkDir = downloadedFile.deletingLastPathComponent().appendingPathComponent("extracted", isDirectory: true)
                let newAppURL = try await Task.detached(priority: .userInitiated) {
                    try Self.extractAppBundle(from: downloadedFile, into: extractWorkDir)
                }.value

                state = .installing(status: "Substituindo aplicativo e reiniciando...")
                try launchSwapScriptAndTerminate(
                    newAppURL: newAppURL,
                    tempRoot: downloadedFile.deletingLastPathComponent()
                )
            } catch {
                state = .error("Falha ao atualizar: \(error.localizedDescription)")
            }
        }
    }

    private func fetchLatestRelease() async throws -> GitHubRelease? {
        var request = URLRequest(url: AppMetadata.releasesAPIURL)
        request.cachePolicy = .reloadIgnoringLocalCacheData
        request.timeoutInterval = 15
        request.setValue("application/vnd.github+json", forHTTPHeaderField: "Accept")
        request.setValue("2022-11-28", forHTTPHeaderField: "X-GitHub-Api-Version")
        request.setValue("Assinador-PDF-SerproID/\(currentVersion)", forHTTPHeaderField: "User-Agent")

        let (data, response) = try await URLSession.shared.data(for: request)
        guard let http = response as? HTTPURLResponse else {
            throw UpdaterError.downloadFailed("Resposta inválida do servidor.")
        }
        if http.statusCode == 404 {
            return nil
        }
        guard (200...299).contains(http.statusCode) else {
            throw UpdaterError.invalidHTTPStatus(http.statusCode)
        }
        return try JSONDecoder().decode(GitHubRelease.self, from: data)
    }

    nonisolated private static func extractAppBundle(from archiveURL: URL, into extractDir: URL) throws -> URL {
        let fm = FileManager.default
        try fm.createDirectory(at: extractDir, withIntermediateDirectories: true)
        let ext = archiveURL.pathExtension.lowercased()

        if ext == "zip" {
            let status = try runTool("/usr/bin/ditto", args: ["-xk", archiveURL.path, extractDir.path])
            guard status == 0 else {
                throw UpdaterError.extractionFailed("Erro ao descompactar arquivo .zip da atualização.")
            }
            guard let appURL = findFirstAppBundle(in: extractDir) else {
                throw UpdaterError.extractionFailed("Nenhum bundle .app válido foi encontrado dentro do .zip.")
            }
            return appURL
        }

        if ext == "dmg" {
            let mountDir = extractDir.deletingLastPathComponent().appendingPathComponent("dmg-mount", isDirectory: true)
            try fm.createDirectory(at: mountDir, withIntermediateDirectories: true)
            let attachStatus = try runTool(
                "/usr/bin/hdiutil",
                args: ["attach", "-nobrowse", "-readonly", "-mountpoint", mountDir.path, archiveURL.path]
            )
            guard attachStatus == 0 else {
                throw UpdaterError.extractionFailed("Erro ao montar imagem .dmg da atualização.")
            }
            defer {
                _ = try? runTool("/usr/bin/hdiutil", args: ["detach", mountDir.path, "-force"])
            }

            guard let mountedApp = findFirstAppBundle(in: mountDir) else {
                throw UpdaterError.extractionFailed("Nenhum bundle .app válido foi encontrado no .dmg.")
            }
            let copiedApp = extractDir.appendingPathComponent(mountedApp.lastPathComponent, isDirectory: true)
            let copyStatus = try runTool("/usr/bin/ditto", args: [mountedApp.path, copiedApp.path])
            guard copyStatus == 0 else {
                throw UpdaterError.extractionFailed("Falha ao copiar aplicativo extraído do .dmg.")
            }
            return copiedApp
        }

        throw UpdaterError.extractionFailed("Formato de atualização não suportado: .\(ext)")
    }

    nonisolated private static func runTool(_ executable: String, args: [String]) throws -> Int32 {
        let proc = Process()
        proc.executableURL = URL(fileURLWithPath: executable)
        proc.arguments = args
        proc.standardOutput = FileHandle.nullDevice
        proc.standardError = FileHandle.nullDevice
        try proc.run()
        proc.waitUntilExit()
        return proc.terminationStatus
    }

    nonisolated private static func findFirstAppBundle(in rootDir: URL) -> URL? {
        let fm = FileManager.default
        guard let enumerator = fm.enumerator(
            at: rootDir,
            includingPropertiesForKeys: [.isDirectoryKey],
            options: [.skipsHiddenFiles]
        ) else {
            return nil
        }

        for case let itemURL as URL in enumerator {
            if itemURL.pathExtension.lowercased() == "app" {
                let infoPlist = itemURL.appendingPathComponent("Contents/Info.plist")
                if fm.fileExists(atPath: infoPlist.path) {
                    return itemURL
                }
                enumerator.skipDescendants()
            }
        }
        return nil
    }

    private func launchSwapScriptAndTerminate(newAppURL: URL, tempRoot: URL) throws {
        let targetAppURL = Bundle.main.bundleURL
        let currentPID = ProcessInfo.processInfo.processIdentifier
        let scriptURL = tempRoot.appendingPathComponent("apply_update.sh")
        let logURL = tempRoot.appendingPathComponent("update.log")

        let script = UpdateInstallScript.scriptContents()
        try script.write(to: scriptURL, atomically: true, encoding: .utf8)
        try FileManager.default.setAttributes([.posixPermissions: 0o700], ofItemAtPath: scriptURL.path)

        FileManager.default.createFile(atPath: logURL.path, contents: nil)
        let logHandle = try? FileHandle(forWritingTo: logURL)

        let backupAppURL = targetAppURL
            .deletingLastPathComponent()
            .appendingPathComponent(".\(targetAppURL.lastPathComponent).bak-\(UUID().uuidString.prefix(8))")

        let proc = Process()
        proc.executableURL = URL(fileURLWithPath: "/usr/bin/nohup")
        proc.arguments = [
            "/bin/sh",
            scriptURL.path,
            "\(currentPID)",
            newAppURL.path,
            targetAppURL.path,
            backupAppURL.path,
            tempRoot.path,
        ]
        proc.standardInput = FileHandle.nullDevice
        proc.standardOutput = logHandle ?? FileHandle.nullDevice
        proc.standardError = logHandle ?? FileHandle.nullDevice
        try proc.run()
        try? logHandle?.close()

        isSheetPresented = false
        for window in NSApp.windows {
            for sheet in window.sheets {
                window.endSheet(sheet)
            }
        }
        UserDefaults.standard.synchronize()

        DispatchQueue.main.asyncAfter(deadline: .now() + 0.15) {
            Task { @MainActor in
                for window in NSApp.windows {
                    window.orderOut(nil)
                }
                NSApp.terminate(nil)
            }
        }
        DispatchQueue.main.asyncAfter(deadline: .now() + 0.6) {
            Darwin.exit(0)
        }
    }
}
