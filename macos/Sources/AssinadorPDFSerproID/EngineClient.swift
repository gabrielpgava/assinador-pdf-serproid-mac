import Foundation

enum EngineClientError: LocalizedError {
    case engineNotFound(String)
    case commandFailed(String)

    var errorDescription: String? {
        switch self {
        case .engineNotFound(let msg):
            return msg
        case .commandFailed(let msg):
            return msg
        }
    }
}

final class EngineClient {
    private enum Runner {
        case binary(URL)
        case uv(uvExecutable: URL, repoRoot: URL)
    }

    private func resolveRunner() throws -> Runner {
        if let envPath = ProcessInfo.processInfo.environment["SERPROID_ENGINE_PATH"],
           !envPath.isEmpty,
           FileManager.default.isExecutableFile(atPath: envPath) {
            return .binary(URL(fileURLWithPath: envPath))
        }

        // 1. Helper empacotado dentro do .app (Contents/Resources/serproid-engine ou Contents/Helpers/serproid-engine)
        let bundledResources = Bundle.main.bundleURL
            .appendingPathComponent("Contents/Resources/serproid-engine/serproid-engine")
        if FileManager.default.isExecutableFile(atPath: bundledResources.path) {
            return .binary(bundledResources)
        }
        let bundledHelpers = Bundle.main.bundleURL
            .appendingPathComponent("Contents/Helpers/serproid-engine/serproid-engine")
        if FileManager.default.isExecutableFile(atPath: bundledHelpers.path) {
            return .binary(bundledHelpers)
        }

        // 2. Fallback de desenvolvimento: encontra pyproject.toml + uv
        if let repoRoot = findRepoRoot(), let uvExe = findUVExecutable() {
            return .uv(uvExecutable: uvExe, repoRoot: repoRoot)
        }

        throw EngineClientError.engineNotFound(
            "Motor de assinatura Python (serproid-engine) não encontrado. "
            + "Compile o bundle com 'make build' ou execute via 'make run'."
        )
    }

    private func findRepoRoot() -> URL? {
        var searchStarts: [URL] = []
        if let envRoot = ProcessInfo.processInfo.environment["SERPROID_REPO_ROOT"], !envRoot.isEmpty {
            searchStarts.append(URL(fileURLWithPath: envRoot))
        }
        searchStarts.append(URL(fileURLWithPath: FileManager.default.currentDirectoryPath))
        if let exeURL = Bundle.main.executableURL {
            searchStarts.append(exeURL.deletingLastPathComponent())
        }

        for start in searchStarts {
            var dir = start.standardizedFileURL
            for _ in 0..<8 {
                let pyproject = dir.appendingPathComponent("pyproject.toml")
                let srcPkg = dir.appendingPathComponent("src/serproid_pdf_signer/signer.py")
                if FileManager.default.fileExists(atPath: pyproject.path),
                   FileManager.default.fileExists(atPath: srcPkg.path) {
                    return dir
                }
                let parent = dir.deletingLastPathComponent()
                if parent.path == dir.path { break }
                dir = parent
            }
        }
        return nil
    }

    private func findUVExecutable() -> URL? {
        let home = FileManager.default.homeDirectoryForCurrentUser.path
        let candidates = [
            "\(home)/.local/bin/uv",
            "/opt/homebrew/bin/uv",
            "/usr/local/bin/uv",
            "/opt/homebrew/opt/uv/bin/uv",
        ]
        for path in candidates where FileManager.default.isExecutableFile(atPath: path) {
            return URL(fileURLWithPath: path)
        }
        if let pathEnv = ProcessInfo.processInfo.environment["PATH"] {
            for entry in pathEnv.split(separator: ":") {
                let full = "\(entry)/uv"
                if FileManager.default.isExecutableFile(atPath: full) {
                    return URL(fileURLWithPath: full)
                }
            }
        }
        return nil
    }

    private func runEngine(arguments: [String]) async throws -> Data {
        let runner = try resolveRunner()
        return try await Task.detached(priority: .userInitiated) {
            let process = Process()
            switch runner {
            case .binary(let binURL):
                process.executableURL = binURL
                process.arguments = arguments
            case .uv(let uvURL, let repoRoot):
                process.executableURL = uvURL
                process.currentDirectoryURL = repoRoot
                process.arguments = ["run", "--directory", repoRoot.path, "assinador-pdf-serproid"] + arguments
            }

            let outPipe = Pipe()
            let errPipe = Pipe()
            process.standardOutput = outPipe
            process.standardError = errPipe

            try process.run()
            let outData = outPipe.fileHandleForReading.readDataToEndOfFile()
            let errData = errPipe.fileHandleForReading.readDataToEndOfFile()
            process.waitUntilExit()

            if process.terminationStatus != 0 {
                if let errJSON = try? JSONDecoder().decode(EngineErrorPayload.self, from: outData) {
                    throw EngineClientError.commandFailed(errJSON.error)
                }
                let stderrStr = String(data: errData, encoding: .utf8)?
                    .trimmingCharacters(in: .whitespacesAndNewlines) ?? ""
                let stdoutStr = String(data: outData, encoding: .utf8)?
                    .trimmingCharacters(in: .whitespacesAndNewlines) ?? ""
                let msg = !stderrStr.isEmpty ? stderrStr : (!stdoutStr.isEmpty ? stdoutStr : "Falha ao executar o motor de assinatura.")
                throw EngineClientError.commandFailed(msg)
            }
            return outData
        }.value
    }

    func listCertificates() async throws -> CertsResponse {
        let data = try await runEngine(arguments: ["certs", "--json"])
        return try JSONDecoder().decode(CertsResponse.self, from: data)
    }

    func createTestSample(outputURL: URL) async throws -> URL {
        let data = try await runEngine(arguments: ["test-sample", "--out", outputURL.path, "--json"])
        let decoded = try JSONDecoder().decode(TestSampleResponse.self, from: data)
        return URL(fileURLWithPath: decoded.samplePdf)
    }

    func signPDF(_ request: SigningRequest) async throws -> SignResponse {
        var args: [String] = [
            request.testMode ? "test-sign" : "sign",
            request.inputURL.path,
            "-o",
            request.outputURL.path,
            "--json",
        ]

        if !request.testMode && !request.certIdHex.isEmpty {
            args += ["--cert-id", request.certIdHex]
        }

        if request.visible {
            let box = request.box
            let boxStr = String(
                format: "%.2f,%.2f,%.2f,%.2f",
                box.x0,
                box.y0,
                box.x1,
                box.y1
            )
            args += ["--page", "\(box.page)", "--box", boxStr]
        } else {
            args.append("--invisible")
        }

        if let logoURL = request.logoURL, FileManager.default.fileExists(atPath: logoURL.path) {
            args += ["--logo", logoURL.path]
        }
        if !request.reason.isEmpty {
            args += ["--reason", request.reason]
        }
        if !request.location.isEmpty {
            args += ["--location", request.location]
        }
        args += ["--extra-line", request.extraLine]
        if !request.showBorder {
            args.append("--no-border")
        }

        let data = try await runEngine(arguments: args)
        return try JSONDecoder().decode(SignResponse.self, from: data)
    }
}
