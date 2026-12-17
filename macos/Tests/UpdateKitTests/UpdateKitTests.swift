import XCTest
@testable import UpdateKit

final class UpdateKitTests: XCTestCase {
    func testSemVerParsingAndComparison() {
        XCTAssertEqual(SemVer("v0.1.0"), SemVer(major: 0, minor: 1, patch: 0))
        XCTAssertEqual(SemVer("0.1.0"), SemVer("v0.1.0"))
        XCTAssertEqual(SemVer("1.2"), SemVer(major: 1, minor: 2, patch: 0))
        XCTAssertNil(SemVer(""))
        XCTAssertNil(SemVer("abc"))

        XCTAssertTrue(UpdateComparison.isNewer(remoteTag: "v0.2.0", currentVersion: "0.1.0"))
        XCTAssertTrue(UpdateComparison.isNewer(remoteTag: "v0.10.0", currentVersion: "0.2.0"))
        XCTAssertFalse(UpdateComparison.isNewer(remoteTag: "v0.1.0", currentVersion: "0.1.0"))
        XCTAssertFalse(UpdateComparison.isNewer(remoteTag: "v0.1.0-beta.1", currentVersion: "0.1.0"))
        XCTAssertTrue(UpdateComparison.isNewer(remoteTag: "v0.1.0", currentVersion: "0.1.0-beta.1"))
    }

    func testPreferredMacOSAssetSelection() {
        let dmg = GitHubReleaseAsset(
            name: "Assinador-PDF-SerproID-macOS.dmg",
            browserDownloadUrl: URL(string: "https://example.com/app.dmg")!,
            size: 50_000_000
        )
        let macZip = GitHubReleaseAsset(
            name: "Assinador-PDF-SerproID-v0.2.0-macOS.zip",
            browserDownloadUrl: URL(string: "https://example.com/app-mac.zip")!,
            size: 48_000_000
        )
        let checksum = GitHubReleaseAsset(
            name: "SHA256SUMS.sha256",
            browserDownloadUrl: URL(string: "https://example.com/sums.sha256")!,
            size: 256
        )
        let linuxZip = GitHubReleaseAsset(
            name: "assinador-linux.zip",
            browserDownloadUrl: URL(string: "https://example.com/linux.zip")!,
            size: 40_000_000
        )

        XCTAssertEqual(UpdateAssetSelector.preferredMacOSAsset(from: [checksum, dmg, linuxZip, macZip]), macZip)
        XCTAssertEqual(UpdateAssetSelector.preferredMacOSAsset(from: [checksum, dmg]), dmg)
        XCTAssertNil(UpdateAssetSelector.preferredMacOSAsset(from: [checksum, linuxZip]))
    }

    func testDecodeGitHubLatestReleaseJSON() throws {
        let json = """
        {
          "tag_name": "v0.2.0",
          "name": "Assinador PDF SerproID v0.2.0",
          "body": "Melhorias de atualização automática.",
          "html_url": "https://github.com/gabrielpgava/assinador-pdf-serproid-mac/releases/tag/v0.2.0",
          "published_at": "2026-12-14T20:00:00Z",
          "draft": false,
          "prerelease": false,
          "assets": [
            {
              "name": "Assinador-PDF-SerproID-v0.2.0-macOS.zip",
              "browser_download_url": "https://github.com/gabrielpgava/assinador-pdf-serproid-mac/releases/download/v0.2.0/Assinador-PDF-SerproID-v0.2.0-macOS.zip",
              "size": 65000000,
              "content_type": "application/zip"
            }
          ]
        }
        """.data(using: .utf8)!

        let release = try JSONDecoder().decode(GitHubRelease.self, from: json)
        XCTAssertEqual(release.tagName, "v0.2.0")
        XCTAssertEqual(release.displayVersion, "0.2.0")
        XCTAssertFalse(release.draft)
        XCTAssertFalse(release.prerelease)
        XCTAssertEqual(release.assets.count, 1)
        XCTAssertEqual(UpdateAssetSelector.preferredMacOSAsset(from: release.assets)?.name, "Assinador-PDF-SerproID-v0.2.0-macOS.zip")
    }

    func testInstallScriptContainsHardeningDirectives() {
        let script = UpdateInstallScript.scriptContents()
        XCTAssertTrue(script.contains("trap '' HUP"))
        XCTAssertTrue(script.contains("/usr/bin/open -n"))
        XCTAssertTrue(script.contains("attempts -ge 100") || script.contains("\"$attempts\" -ge 100"))
    }

    func testInstallScriptSwapsBundleAfterOldProcessExits() throws {
        let fm = FileManager.default
        let rootDir = fm.temporaryDirectory.appendingPathComponent("updatekit-test-\(UUID().uuidString)", isDirectory: true)
        try fm.createDirectory(at: rootDir, withIntermediateDirectories: true)
        defer {
            try? fm.removeItem(at: rootDir)
        }

        let targetDir = rootDir.appendingPathComponent("apps", isDirectory: true)
        let targetApp = targetDir.appendingPathComponent("Assinador PDF SerproID.app", isDirectory: true)
        let backupApp = targetDir.appendingPathComponent(".Assinador PDF SerproID.app.bak-12345678", isDirectory: true)
        let tempRoot = rootDir.appendingPathComponent("temp-root", isDirectory: true)
        let newApp = tempRoot.appendingPathComponent("extracted/Assinador PDF SerproID.app", isDirectory: true)

        try fm.createDirectory(at: targetApp, withIntermediateDirectories: true)
        try fm.createDirectory(at: newApp, withIntermediateDirectories: true)

        try "0.1.0".write(to: targetApp.appendingPathComponent("version.txt"), atomically: true, encoding: .utf8)
        try "0.1.1".write(to: newApp.appendingPathComponent("version.txt"), atomically: true, encoding: .utf8)

        let scriptURL = tempRoot.appendingPathComponent("apply_update.sh")
        try UpdateInstallScript.scriptContents().write(to: scriptURL, atomically: true, encoding: .utf8)
        try fm.setAttributes([.posixPermissions: 0o700], ofItemAtPath: scriptURL.path)

        let dummyProc = Process()
        dummyProc.executableURL = URL(fileURLWithPath: "/bin/sleep")
        dummyProc.arguments = ["0.3"]
        try dummyProc.run()

        let updateProc = Process()
        updateProc.executableURL = URL(fileURLWithPath: "/bin/sh")
        updateProc.arguments = [
            scriptURL.path,
            "\(dummyProc.processIdentifier)",
            newApp.path,
            targetApp.path,
            backupApp.path,
            tempRoot.path,
        ]
        var env = ProcessInfo.processInfo.environment
        env["ASSINADOR_UPDATER_SKIP_RELAUNCH"] = "1"
        updateProc.environment = env

        try updateProc.run()
        dummyProc.waitUntilExit()
        updateProc.waitUntilExit()

        XCTAssertEqual(updateProc.terminationStatus, 0)
        let updatedVersion = try String(contentsOf: targetApp.appendingPathComponent("version.txt"), encoding: .utf8)
        XCTAssertEqual(updatedVersion, "0.1.1")
        XCTAssertFalse(fm.fileExists(atPath: backupApp.path))
        XCTAssertFalse(fm.fileExists(atPath: tempRoot.path))
    }
}
