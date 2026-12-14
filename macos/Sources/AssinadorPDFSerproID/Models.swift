import CoreGraphics
import Foundation

enum AppMetadata {
    static let appName = "Assinador PDF SerproID"
    static let appSlug = "assinador-pdf-serproid"
    static let version = "0.1.0"
    static var currentVersion: String {
        if let v = Bundle.main.infoDictionary?["CFBundleShortVersionString"] as? String, !v.isEmpty {
            return v
        }
        return version
    }
    static let tagline = "Assinatura digital de PDFs no macOS com SerproID (ICP-Brasil)"
    static let developerName = "Ideal Opposite"
    static let developerURL = URL(string: "https://idealopposite.com")!
    static let repoDisplayName = "github.com/gabrielpgava/assinador-pdf-serproid-mac"
    static let repoURL = URL(string: "https://github.com/gabrielpgava/assinador-pdf-serproid-mac")!
    static let releasesAPIURL = URL(string: "https://api.github.com/repos/gabrielpgava/assinador-pdf-serproid-mac/releases/latest")!
    static let licenseName = "PolyForm Shield License 1.0.0"
    static let licenseURL = URL(string: "https://polyformproject.org/licenses/shield/1.0.0")!
    static let copyright = "Copyright © 2026 Ideal Opposite"
}

enum PositionPreset {
    case bottomCenter
    case bottomRight
    case middleCenter
}

struct SignatureBox: Equatable {
    var page: Int
    var x0: Double
    var y0: Double
    var x1: Double
    var y1: Double

    var width: Double { x1 - x0 }
    var height: Double { y1 - y0 }

    func clamped(
        pageSize: CGSize,
        minWidth: Double = 120.0,
        minHeight: Double = 40.0
    ) -> SignatureBox {
        let maxW = max(minWidth, Double(pageSize.width))
        let maxH = max(minHeight, Double(pageSize.height))
        let w = min(max(width, minWidth), maxW)
        let h = min(max(height, minHeight), maxH)
        let nx0 = min(max(0.0, x0), maxW - w)
        let ny0 = min(max(0.0, y0), maxH - h)
        return SignatureBox(
            page: max(0, page),
            x0: (nx0 * 100.0).rounded() / 100.0,
            y0: (ny0 * 100.0).rounded() / 100.0,
            x1: ((nx0 + w) * 100.0).rounded() / 100.0,
            y1: ((ny0 + h) * 100.0).rounded() / 100.0
        )
    }

    static func preset(
        _ kind: PositionPreset,
        page: Int,
        pageSize: CGSize,
        width: Double,
        height: Double
    ) -> SignatureBox {
        let pw = max(120.0, Double(pageSize.width))
        let ph = max(40.0, Double(pageSize.height))
        let w = min(max(120.0, width), max(120.0, pw - 24.0))
        let h = min(max(40.0, height), max(40.0, ph - 24.0))

        let x0: Double
        let y0: Double
        switch kind {
        case .bottomCenter:
            x0 = max(0.0, (pw - w) / 2.0)
            y0 = ph > 200.0 ? 90.0 : max(12.0, (ph - h) / 2.0)
        case .bottomRight:
            x0 = max(24.0, pw - w - 36.0)
            y0 = ph > 200.0 ? 72.0 : 16.0
        case .middleCenter:
            x0 = max(0.0, (pw - w) / 2.0)
            y0 = max(0.0, (ph - h) / 2.0)
        }
        return SignatureBox(page: page, x0: x0, y0: y0, x1: x0 + w, y1: y0 + h).clamped(pageSize: pageSize)
    }
}

struct EnvironmentInfo: Codable {
    let platform: String
    let isMacos: Bool
    let pkcs11Library: String?
    let icpBrasilChainCount: Int
    let icpBrasilChainFiles: [String]
    let ready: Bool

    enum CodingKeys: String, CodingKey {
        case platform
        case isMacos = "is_macos"
        case pkcs11Library = "pkcs11_library"
        case icpBrasilChainCount = "icp_brasil_chain_count"
        case icpBrasilChainFiles = "icp_brasil_chain_files"
        case ready
    }
}

struct SerproCertificate: Codable, Identifiable, Hashable {
    let label: String
    let commonName: String
    let issuerCn: String
    let certIdHex: String
    let serialHex: String
    let notBefore: String
    let notAfter: String
    let hasPrivateKey: Bool

    var id: String { certIdHex }

    var shortValidUntil: String {
        // Espera ISO-8601 (YYYY-MM-DD...)
        let prefix = String(notAfter.prefix(10))
        let parts = prefix.split(separator: "-")
        if parts.count == 3 {
            return "\(parts[2])/\(parts[1])/\(parts[0])"
        }
        return prefix
    }

    var displayLabel: String {
        "\(commonName) (válido até \(shortValidUntil))"
    }

    enum CodingKeys: String, CodingKey {
        case label
        case commonName = "common_name"
        case issuerCn = "issuer_cn"
        case certIdHex = "cert_id_hex"
        case serialHex = "serial_hex"
        case notBefore = "not_before"
        case notAfter = "not_after"
        case hasPrivateKey = "has_private_key"
    }
}

struct CertsResponse: Codable {
    let environment: EnvironmentInfo
    let certificates: [SerproCertificate]
    let error: String?
}

struct ValidationInfo: Codable {
    let intact: Bool
    let valid: Bool
    let trusted: Bool
    let bottomLine: Bool

    enum CodingKeys: String, CodingKey {
        case intact
        case valid
        case trusted
        case bottomLine = "bottom_line"
    }
}

struct SignResponse: Codable, Identifiable {
    var id: String { outputPath + ":" + fieldName }
    let outputPath: String
    let fieldName: String
    let signerCn: String
    let validation: ValidationInfo?

    enum CodingKeys: String, CodingKey {
        case outputPath = "output_path"
        case fieldName = "field_name"
        case signerCn = "signer_cn"
        case validation
    }
}

struct TestSampleResponse: Codable {
    let samplePdf: String

    enum CodingKeys: String, CodingKey {
        case samplePdf = "sample_pdf"
    }
}

struct EngineErrorPayload: Codable {
    let error: String
}

struct SigningRequest {
    let inputURL: URL
    let outputURL: URL
    let certIdHex: String
    let visible: Bool
    let box: SignatureBox
    let logoURL: URL?
    let reason: String
    let location: String
    let extraLine: String
    let showBorder: Bool
    let testMode: Bool
}
