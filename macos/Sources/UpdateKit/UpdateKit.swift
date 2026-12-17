import Foundation

public struct SemVer: Comparable, Equatable, Hashable, Sendable, CustomStringConvertible {
    public let major: Int
    public let minor: Int
    public let patch: Int
    public let preRelease: String?

    public init(major: Int, minor: Int, patch: Int, preRelease: String? = nil) {
        self.major = major
        self.minor = minor
        self.patch = patch
        self.preRelease = preRelease
    }

    public init?(_ raw: String) {
        var trimmed = raw.trimmingCharacters(in: .whitespacesAndNewlines)
        if trimmed.hasPrefix("v") || trimmed.hasPrefix("V") {
            trimmed.removeFirst()
        }
        guard !trimmed.isEmpty else { return nil }

        // Remove metadados de build (+...)
        let noBuild = String(trimmed.split(separator: "+", maxSplits: 1).first ?? "")
        let mainAndPre = noBuild.split(separator: "-", maxSplits: 1, omittingEmptySubsequences: false)
        let coreStr = String(mainAndPre[0])
        let preStr = mainAndPre.count > 1 && !mainAndPre[1].isEmpty ? String(mainAndPre[1]) : nil

        let parts = coreStr.split(separator: ".", omittingEmptySubsequences: false)
        guard !parts.isEmpty, parts.count <= 3 else { return nil }

        var nums: [Int] = []
        for p in parts {
            guard !p.isEmpty, let val = Int(p), val >= 0 else { return nil }
            nums.append(val)
        }
        while nums.count < 3 {
            nums.append(0)
        }

        self.major = nums[0]
        self.minor = nums[1]
        self.patch = nums[2]
        self.preRelease = preStr
    }

    public var description: String {
        if let preRelease {
            return "\(major).\(minor).\(patch)-\(preRelease)"
        }
        return "\(major).\(minor).\(patch)"
    }

    public static func < (lhs: SemVer, rhs: SemVer) -> Bool {
        if lhs.major != rhs.major { return lhs.major < rhs.major }
        if lhs.minor != rhs.minor { return lhs.minor < rhs.minor }
        if lhs.patch != rhs.patch { return lhs.patch < rhs.patch }

        switch (lhs.preRelease, rhs.preRelease) {
        case (nil, nil):
            return false
        case (nil, .some):
            return false // estável > pré-release
        case (.some, nil):
            return true // pré-release < estável
        case (.some(let lPre), .some(let rPre)):
            return comparePreRelease(lPre, rPre)
        }
    }

    private static func comparePreRelease(_ lhs: String, _ rhs: String) -> Bool {
        let lParts = lhs.split(separator: ".", omittingEmptySubsequences: false)
        let rParts = rhs.split(separator: ".", omittingEmptySubsequences: false)
        for (l, r) in zip(lParts, rParts) {
            if l == r { continue }
            if let lNum = Int(l), let rNum = Int(r) {
                return lNum < rNum
            }
            if Int(l) != nil { return true }
            if Int(r) != nil { return false }
            return String(l) < String(r)
        }
        return lParts.count < rParts.count
    }
}

public struct GitHubReleaseAsset: Codable, Equatable, Sendable {
    public let name: String
    public let browserDownloadUrl: URL
    public let size: Int
    public let contentType: String?

    public init(name: String, browserDownloadUrl: URL, size: Int, contentType: String? = nil) {
        self.name = name
        self.browserDownloadUrl = browserDownloadUrl
        self.size = size
        self.contentType = contentType
    }

    enum CodingKeys: String, CodingKey {
        case name
        case browserDownloadUrl = "browser_download_url"
        case size
        case contentType = "content_type"
    }
}

public struct GitHubRelease: Codable, Equatable, Sendable {
    public let tagName: String
    public let name: String?
    public let body: String?
    public let htmlUrl: URL
    public let publishedAt: String?
    public let draft: Bool
    public let prerelease: Bool
    public let assets: [GitHubReleaseAsset]

    public init(
        tagName: String,
        name: String? = nil,
        body: String? = nil,
        htmlUrl: URL,
        publishedAt: String? = nil,
        draft: Bool = false,
        prerelease: Bool = false,
        assets: [GitHubReleaseAsset] = []
    ) {
        self.tagName = tagName
        self.name = name
        self.body = body
        self.htmlUrl = htmlUrl
        self.publishedAt = publishedAt
        self.draft = draft
        self.prerelease = prerelease
        self.assets = assets
    }

    public var displayVersion: String {
        if let v = SemVer(tagName) {
            return v.description
        }
        return tagName.trimmingCharacters(in: .whitespacesAndNewlines)
    }

    enum CodingKeys: String, CodingKey {
        case tagName = "tag_name"
        case name
        case body
        case htmlUrl = "html_url"
        case publishedAt = "published_at"
        case draft
        case prerelease
        case assets
    }
}

public enum UpdateAssetSelector {
    private static let excludedTokens = [
        "linux", "windows", "win32", "win64", ".exe", ".msi", ".deb", ".rpm", ".appimage", ".sha256", ".sig", ".asc",
    ]
    private static let macTokens = ["macos", "mac", "darwin", "osx", "universal", "arm64"]

    public static func preferredMacOSAsset(from assets: [GitHubReleaseAsset]) -> GitHubReleaseAsset? {
        let validAssets = assets.filter { asset in
            let lower = asset.name.lowercased()
            return !excludedTokens.contains { lower.contains($0) }
        }

        // 1. .zip explicitamente macOS/darwin/arm64/universal
        if let macZip = validAssets.first(where: { asset in
            let lower = asset.name.lowercased()
            return lower.hasSuffix(".zip") && macTokens.contains { lower.contains($0) }
        }) {
            return macZip
        }

        // 2. Qualquer .zip compatível
        if let anyZip = validAssets.first(where: { $0.name.lowercased().hasSuffix(".zip") }) {
            return anyZip
        }

        // 3. .dmg explicitamente macOS
        if let macDmg = validAssets.first(where: { asset in
            let lower = asset.name.lowercased()
            return lower.hasSuffix(".dmg") && macTokens.contains { lower.contains($0) }
        }) {
            return macDmg
        }

        // 4. Qualquer .dmg
        if let anyDmg = validAssets.first(where: { $0.name.lowercased().hasSuffix(".dmg") }) {
            return anyDmg
        }

        return nil
    }
}

public enum UpdateComparison {
    public static func isNewer(remoteTag: String, currentVersion: String) -> Bool {
        guard let remote = SemVer(remoteTag), let current = SemVer(currentVersion) else {
            return false
        }
        return remote > current
    }
}

public enum UpdateInstallScript {
    public static func scriptContents() -> String {
        """
        #!/bin/sh
        set -eu
        trap '' HUP

        OLD_PID="$1"
        NEW_APP="$2"
        TARGET_APP="$3"
        BACKUP_APP="$4"
        TEMP_ROOT="$5"

        attempts=0
        while kill -0 "$OLD_PID" 2>/dev/null; do
            attempts=$((attempts + 1))
            if [ "$attempts" -ge 100 ]; then
                echo "Erro: processo anterior ($OLD_PID) nao encerrou a tempo." >&2
                exit 1
            fi
            sleep 0.2
        done

        rm -rf "$BACKUP_APP"
        if [ -d "$TARGET_APP" ]; then
            mv "$TARGET_APP" "$BACKUP_APP"
        fi

        if /usr/bin/ditto "$NEW_APP" "$TARGET_APP"; then
            rm -rf "$BACKUP_APP" || true
        else
            rm -rf "$TARGET_APP" || true
            if [ -d "$BACKUP_APP" ]; then
                mv "$BACKUP_APP" "$TARGET_APP"
            fi
            exit 1
        fi

        /usr/bin/xattr -dr com.apple.quarantine "$TARGET_APP" 2>/dev/null || true
        sleep 0.3
        if [ "${ASSINADOR_UPDATER_SKIP_RELAUNCH:-0}" != "1" ]; then
            /usr/bin/open -n "$TARGET_APP"
        fi
        rm -rf "$TEMP_ROOT" || true
        """
    }
}
