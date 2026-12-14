import AppKit
import Foundation
import PDFKit
import UniformTypeIdentifiers

enum CertStatusLevel {
    case loading
    case ready
    case warning
    case error
    case testMode
}

enum CanvasAction {
    case zoomIn
    case zoomOut
    case fitToView
}

@MainActor
final class AppState: ObservableObject {
    static let pinTimeoutSeconds = 40

    @Published var pdfURL: URL?
    @Published var pdfDocument: PDFDocument?
    @Published var currentPageIndex: Int = 0
    @Published var pageCount: Int = 0
    @Published var pageSizePt: CGSize = CGSize(width: 595, height: 842)
    @Published var zoomPercent: Int = 100

    @Published var signatureBox: SignatureBox = SignatureBox(page: 0, x0: 137, y0: 90, x1: 457, y1: 156)
    @Published var isVisible: Bool = true

    @Published var certificates: [SerproCertificate] = []
    @Published var selectedCertIdHex: String = ""
    @Published var certStatusText: String = "Verificando módulo SerproID..."
    @Published var certStatusLevel: CertStatusLevel = .loading

    @Published var logoURL: URL?
    @Published var extraLine: String = "Certificado ICP-Brasil (SerproID)"
    @Published var reason: String = "Assinatura digital ICP-Brasil (SerproID)"
    @Published var location: String = ""
    @Published var showBorder: Bool = true

    @Published var isTestMode: Bool
    @Published var isSigning: Bool = false
    @Published var countdownSeconds: Int = pinTimeoutSeconds
    @Published var signStatusMessage: String = ""
    @Published var completedSignResult: SignResponse?
    @Published var errorAlertMessage: String?

    @Published var pendingCanvasAction: (id: UUID, action: CanvasAction)?

    private let engine = EngineClient()
    private let defaults = UserDefaults.standard
    private var countdownTimer: Timer?
    private var testWorkDir: URL?

    private enum PrefKeys {
        static let logoPath = "logo_path"
        static let extraLine = "extra_line"
        static let reason = "reason"
        static let location = "location"
        static let showBorder = "show_border"
        static let boxWidth = "box_width"
        static let boxHeight = "box_height"
    }

    init(initialPDF: URL? = nil, testMode: Bool = false) {
        self.isTestMode = testMode
        loadPreferences()
        refreshCertificates()

        if let initialPDF {
            openPDF(url: initialPDF)
        } else if testMode {
            loadTestSamplePDF()
        }
    }

    var currentSignerDisplayName: String {
        if isTestMode {
            return "Certificado de Teste Local (Sem Validade Juridica)"
        }
        if let cert = certificates.first(where: { $0.certIdHex == selectedCertIdHex }) ?? certificates.first {
            return cert.commonName
        }
        return "Assinante SerproID"
    }

    var pageDimensionsText: String {
        let w = pageSizePt.width
        let h = pageSizePt.height
        let mmW = w * 25.4 / 72.0
        let mmH = h * 25.4 / 72.0
        return String(format: "Página: %.0f×%.0f pt (%.0f×%.0f mm)", w, h, mmW, mmH)
    }

    func triggerCanvasAction(_ action: CanvasAction) {
        pendingCanvasAction = (UUID(), action)
    }

    func loadPreferences() {
        if let savedLogo = defaults.string(forKey: PrefKeys.logoPath),
           !savedLogo.isEmpty,
           FileManager.default.fileExists(atPath: savedLogo) {
            logoURL = URL(fileURLWithPath: savedLogo)
        }
        if let savedExtra = defaults.string(forKey: PrefKeys.extraLine) {
            extraLine = savedExtra
        }
        if let savedReason = defaults.string(forKey: PrefKeys.reason) {
            reason = savedReason
        }
        if let savedLoc = defaults.string(forKey: PrefKeys.location) {
            location = savedLoc
        }
        if defaults.object(forKey: PrefKeys.showBorder) != nil {
            showBorder = defaults.bool(forKey: PrefKeys.showBorder)
        }
        let savedW = defaults.double(forKey: PrefKeys.boxWidth)
        let savedH = defaults.double(forKey: PrefKeys.boxHeight)
        if savedW >= 120.0 && savedH >= 40.0 {
            signatureBox = SignatureBox(
                page: 0,
                x0: 137.0,
                y0: 90.0,
                x1: 137.0 + savedW,
                y1: 90.0 + savedH
            )
        }
    }

    func savePreferences() {
        defaults.set(logoURL?.path ?? "", forKey: PrefKeys.logoPath)
        defaults.set(extraLine, forKey: PrefKeys.extraLine)
        defaults.set(reason, forKey: PrefKeys.reason)
        defaults.set(location, forKey: PrefKeys.location)
        defaults.set(showBorder, forKey: PrefKeys.showBorder)
        defaults.set(signatureBox.width, forKey: PrefKeys.boxWidth)
        defaults.set(signatureBox.height, forKey: PrefKeys.boxHeight)
    }

    func refreshCertificates() {
        if isTestMode {
            certStatusLevel = .testMode
            certStatusText = "Modo de Teste ativo — assinatura local sem SerproID."
            return
        }

        certStatusLevel = .loading
        certStatusText = "Verificando módulo SerproID..."

        Task {
            do {
                let resp = try await engine.listCertificates()
                let usable = resp.certificates.filter { $0.hasPrivateKey }
                self.certificates = usable.isEmpty ? resp.certificates : usable
                if let first = self.certificates.first {
                    if !self.certificates.contains(where: { $0.certIdHex == self.selectedCertIdHex }) {
                        self.selectedCertIdHex = first.certIdHex
                    }
                    let libName = resp.environment.pkcs11Library.map { URL(fileURLWithPath: $0).lastPathComponent } ?? "SerproID"
                    self.certStatusLevel = .ready
                    self.certStatusText = "Conectado a \(libName) • \(self.certificates.count) certificado(s) pronto(s)"
                } else if !resp.environment.ready {
                    self.certStatusLevel = .error
                    self.certStatusText = "SerproID Desktop não encontrado em /Applications."
                } else {
                    self.certStatusLevel = .warning
                    self.certStatusText = resp.error ?? "Módulo encontrado, mas nenhum certificado ativo foi listado."
                }
            } catch {
                self.certStatusLevel = .error
                self.certStatusText = error.localizedDescription
            }
        }
    }

    func loadTestSamplePDF() {
        Task {
            do {
                let dir = FileManager.default.temporaryDirectory
                    .appendingPathComponent("serproid-swift-test-\(UUID().uuidString)", isDirectory: true)
                try FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true)
                self.testWorkDir = dir
                let target = dir.appendingPathComponent("documento_teste.pdf")
                let generated = try await engine.createTestSample(outputURL: target)
                self.openPDF(url: generated)
            } catch {
                self.errorAlertMessage = error.localizedDescription
            }
        }
    }

    func openPDFPanel() {
        let panel = NSOpenPanel()
        panel.title = "Selecionar PDF para assinar"
        panel.allowedContentTypes = [.pdf]
        panel.allowsMultipleSelection = false
        panel.canChooseDirectories = false
        if let cur = pdfURL {
            panel.directoryURL = cur.deletingLastPathComponent()
        }
        if panel.runModal() == .OK, let url = panel.url {
            openPDF(url: url)
        }
    }

    func openPDF(url: URL) {
        let resolved = url.standardizedFileURL
        guard let doc = PDFDocument(url: resolved), doc.pageCount > 0 else {
            errorAlertMessage = "Não foi possível abrir o PDF: \(resolved.lastPathComponent)"
            return
        }
        pdfURL = resolved
        pdfDocument = doc
        pageCount = doc.pageCount

        let targetPage = max(0, doc.pageCount - 1)
        currentPageIndex = targetPage
        if let page = doc.page(at: targetPage) {
            let bounds = page.bounds(for: .cropBox)
            pageSizePt = bounds.size
            let savedW = max(120.0, signatureBox.width)
            let savedH = max(40.0, signatureBox.height)
            signatureBox = SignatureBox.preset(
                .bottomCenter,
                page: targetPage,
                pageSize: bounds.size,
                width: savedW,
                height: savedH
            )
        }
    }

    func goToPage(_ index: Int) {
        guard let doc = pdfDocument, doc.pageCount > 0 else { return }
        let clamped = max(0, min(index, doc.pageCount - 1))
        currentPageIndex = clamped
        if let page = doc.page(at: clamped) {
            let bounds = page.bounds(for: .cropBox)
            pageSizePt = bounds.size
            signatureBox = SignatureBox(
                page: clamped,
                x0: signatureBox.x0,
                y0: signatureBox.y0,
                x1: signatureBox.x1,
                y1: signatureBox.y1
            ).clamped(pageSize: bounds.size)
        }
    }

    func applyPreset(_ preset: PositionPreset) {
        signatureBox = SignatureBox.preset(
            preset,
            page: currentPageIndex,
            pageSize: pageSizePt,
            width: signatureBox.width,
            height: signatureBox.height
        )
    }

    func updateBoxFromFields(x0: Double? = nil, y0: Double? = nil, width: Double? = nil, height: Double? = nil) {
        let nx0 = x0 ?? signatureBox.x0
        let ny0 = y0 ?? signatureBox.y0
        let nw = max(120.0, width ?? signatureBox.width)
        let nh = max(40.0, height ?? signatureBox.height)
        signatureBox = SignatureBox(
            page: currentPageIndex,
            x0: nx0,
            y0: ny0,
            x1: nx0 + nw,
            y1: ny0 + nh
        ).clamped(pageSize: pageSizePt)
    }

    func chooseLogoPanel() {
        let panel = NSOpenPanel()
        panel.title = "Selecionar Logo para o Carimbo"
        panel.allowedContentTypes = [.png, .jpeg, .webP]
        panel.allowsMultipleSelection = false
        panel.canChooseDirectories = false
        if let cur = logoURL {
            panel.directoryURL = cur.deletingLastPathComponent()
        }
        if panel.runModal() == .OK, let url = panel.url {
            logoURL = url
            savePreferences()
        }
    }

    func clearLogo() {
        logoURL = nil
        savePreferences()
    }

    func signCurrentPDF() {
        guard let inputURL = pdfURL else {
            errorAlertMessage = "Abra um arquivo PDF antes de assinar."
            return
        }
        if !isTestMode && certStatusLevel == .error && certificates.isEmpty {
            errorAlertMessage = "SerproID Desktop não encontrado ou nenhum certificado disponível."
            return
        }

        let savePanel = NSSavePanel()
        savePanel.title = "Salvar PDF Assinado"
        savePanel.allowedContentTypes = [.pdf]
        savePanel.directoryURL = inputURL.deletingLastPathComponent()
        savePanel.nameFieldStringValue = "\(inputURL.deletingPathExtension().lastPathComponent)_assinado.pdf"

        guard savePanel.runModal() == .OK, let outputURL = savePanel.url else {
            return
        }

        if outputURL.standardizedFileURL == inputURL.standardizedFileURL {
            errorAlertMessage = "Para preservar o arquivo original, salve o PDF assinado com outro nome."
            return
        }

        savePreferences()

        let request = SigningRequest(
            inputURL: inputURL,
            outputURL: outputURL,
            certIdHex: selectedCertIdHex,
            visible: isVisible,
            box: signatureBox,
            logoURL: logoURL,
            reason: reason.trimmingCharacters(in: .whitespacesAndNewlines),
            location: location.trimmingCharacters(in: .whitespacesAndNewlines),
            extraLine: extraLine.trimmingCharacters(in: .whitespacesAndNewlines),
            showBorder: showBorder,
            testMode: isTestMode
        )

        isSigning = true
        if isTestMode {
            signStatusMessage = "Assinando com certificado local efêmero (Modo de Teste)..."
        } else {
            countdownSeconds = Self.pinTimeoutSeconds
            signStatusMessage = "Aguardando aprovação do PIN no aplicativo SerproID no celular... (\(countdownSeconds)s)"
            startCountdown()
        }

        Task {
            do {
                let result = try await engine.signPDF(request)
                self.stopSigningUI()
                self.completedSignResult = result
            } catch {
                self.stopSigningUI()
                self.errorAlertMessage = error.localizedDescription
            }
        }
    }

    private func startCountdown() {
        countdownTimer?.invalidate()
        countdownTimer = Timer.scheduledTimer(withTimeInterval: 1.0, repeats: true) { [weak self] _ in
            Task { @MainActor in
                guard let self else { return }
                if self.countdownSeconds > 1 {
                    self.countdownSeconds -= 1
                    self.signStatusMessage = "Aguardando aprovação do PIN no aplicativo SerproID no celular... (\(self.countdownSeconds)s)"
                } else {
                    self.countdownSeconds = 0
                    self.signStatusMessage = "Finalizando comunicação com o SerproID..."
                }
            }
        }
    }

    private func stopSigningUI() {
        countdownTimer?.invalidate()
        countdownTimer = nil
        isSigning = false
        signStatusMessage = ""
    }

    func revealInFinder(_ path: String) {
        NSWorkspace.shared.activateFileViewerSelecting([URL(fileURLWithPath: path)])
    }

    func openFile(_ path: String) {
        NSWorkspace.shared.open(URL(fileURLWithPath: path))
    }
}
