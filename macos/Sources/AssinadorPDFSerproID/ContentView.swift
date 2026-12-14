import AppKit
import SwiftUI
import UniformTypeIdentifiers

struct ContentView: View {
    @ObservedObject var state: AppState
    @ObservedObject var updater: UpdateManager
    @State private var isDropTargeted = false
    @State private var isUpdateBannerDismissed = false

    private var numberFormatter: NumberFormatter {
        let f = NumberFormatter()
        f.numberStyle = .decimal
        f.maximumFractionDigits = 1
        f.minimumFractionDigits = 0
        return f
    }

    private var intFormatter: NumberFormatter {
        let f = NumberFormatter()
        f.numberStyle = .none
        f.allowsFloats = false
        return f
    }

    var body: some View {
        HStack(spacing: 0) {
            leftCanvasPane
            Divider()
            rightInspectorPane
        }
        .frame(minWidth: 860, minHeight: 580)
        .toolbar {
            ToolbarItemGroup(placement: .navigation) {
                Button {
                    state.openPDFPanel()
                } label: {
                    Label("Abrir PDF", systemImage: "doc.badge.plus")
                }
                .help("Abrir documento PDF (⌘O)")
            }

            ToolbarItemGroup(placement: .principal) {
                HStack(spacing: 4) {
                    Button {
                        state.goToPage(state.currentPageIndex - 1)
                    } label: {
                        Image(systemName: "chevron.left")
                    }
                    .disabled(state.pdfDocument == nil || state.currentPageIndex <= 0)
                    .help("Página anterior")

                    Text(state.pageCount > 0 ? "\(state.currentPageIndex + 1) / \(state.pageCount)" : "—")
                        .font(.callout.monospacedDigit())
                        .frame(minWidth: 46)

                    Button {
                        state.goToPage(state.currentPageIndex + 1)
                    } label: {
                        Image(systemName: "chevron.right")
                    }
                    .disabled(state.pdfDocument == nil || state.currentPageIndex >= state.pageCount - 1)
                    .help("Próxima página")

                    Button("Última") {
                        state.goToPage(state.pageCount - 1)
                    }
                    .disabled(state.pdfDocument == nil || state.currentPageIndex >= state.pageCount - 1)
                }
            }

            ToolbarItemGroup(placement: .primaryAction) {
                Button {
                    state.triggerCanvasAction(.zoomOut)
                } label: {
                    Image(systemName: "minus.magnifyingglass")
                }
                .disabled(state.pdfDocument == nil)
                .help("Diminuir zoom")

                Button("Ajustar") {
                    state.triggerCanvasAction(.fitToView)
                }
                .disabled(state.pdfDocument == nil)

                Button {
                    state.triggerCanvasAction(.zoomIn)
                } label: {
                    Image(systemName: "plus.magnifyingglass")
                }
                .disabled(state.pdfDocument == nil)
                .help("Aumentar zoom")

                Button("Centralizar") {
                    state.applyPreset(.bottomCenter)
                }
                .disabled(state.pdfDocument == nil || !state.isVisible)
                .help("Centralizar quadro da assinatura na página")
            }
        }
        .alert("Aviso", isPresented: Binding(
            get: { state.errorAlertMessage != nil },
            set: { if !$0 { state.errorAlertMessage = nil } }
        )) {
            Button("OK", role: .cancel) { state.errorAlertMessage = nil }
        } message: {
            Text(state.errorAlertMessage ?? "")
        }
        .sheet(item: $state.completedSignResult) { result in
            SignSuccessSheet(result: result, isTestMode: state.isTestMode) {
                state.revealInFinder(result.outputPath)
            } onOpenPDF: {
                state.openFile(result.outputPath)
            }
        }
        .sheet(isPresented: $updater.isSheetPresented) {
            UpdateView(updater: updater)
        }
        .alert("Atualizações", isPresented: Binding(
            get: { updater.upToDateAlertMessage != nil },
            set: { if !$0 { updater.upToDateAlertMessage = nil } }
        )) {
            Button("OK", role: .cancel) { updater.upToDateAlertMessage = nil }
        } message: {
            Text(updater.upToDateAlertMessage ?? "")
        }
    }

    private var leftCanvasPane: some View {
        VStack(spacing: 0) {
            if let release = updater.availableRelease, !isUpdateBannerDismissed {
                HStack(spacing: 10) {
                    Image(systemName: "arrow.down.circle.fill")
                        .foregroundStyle(Color.accentColor)
                    Text("Nova versão v\(release.displayVersion) disponível no GitHub.")
                        .font(.caption.weight(.semibold))
                    Spacer()
                    Button("Atualizar...") {
                        updater.isSheetPresented = true
                    }
                    .controlSize(.small)
                    .buttonStyle(.borderedProminent)
                    Button {
                        isUpdateBannerDismissed = true
                    } label: {
                        Image(systemName: "xmark")
                            .font(.caption)
                    }
                    .buttonStyle(.plain)
                    .help("Ocultar aviso")
                }
                .padding(.horizontal, 12)
                .padding(.vertical, 7)
                .background(Color.accentColor.opacity(0.12))
                Divider()
            }

            if state.isTestMode {
                HStack(spacing: 8) {
                    Image(systemName: "wrench.and.screwdriver.fill")
                        .foregroundStyle(.orange)
                    Text("MODO DE TESTE ATIVO — PDF de exemplo e certificado RSA-2048 efêmero local (sem validade jurídica / não envia PIN ao SerproID).")
                        .font(.caption.weight(.semibold))
                        .foregroundStyle(Color(nsColor: .brown))
                    Spacer()
                }
                .padding(.horizontal, 12)
                .padding(.vertical, 8)
                .background(Color.orange.opacity(0.14))
                Divider()
            }

            ZStack {
                if state.pdfDocument != nil {
                    PDFCanvasView(state: state)
                } else {
                    emptyDropView
                }

                if isDropTargeted {
                    RoundedRectangle(cornerRadius: 12, style: .continuous)
                        .strokeBorder(Color.accentColor, style: StrokeStyle(lineWidth: 2.5, dash: [8, 5]))
                        .background(Color.accentColor.opacity(0.08))
                        .padding(16)
                }
            }
            .onDrop(of: [.fileURL], isTargeted: $isDropTargeted) { providers in
                handleDrop(providers: providers)
            }

            if state.isSigning {
                Divider()
                HStack(spacing: 12) {
                    ProgressView()
                        .controlSize(.small)
                    Text(state.signStatusMessage)
                        .font(.callout)
                        .lineLimit(1)
                        .truncationMode(.tail)
                    Spacer()
                    if !state.isTestMode {
                        ProgressView(
                            value: Double(state.countdownSeconds),
                            total: Double(AppState.pinTimeoutSeconds)
                        )
                        .frame(width: 140)
                    }
                }
                .padding(.horizontal, 12)
                .padding(.vertical, 8)
                .background(Color.accentColor.opacity(0.08))
            }

            Divider()
            HStack(spacing: 12) {
                Text(state.pdfURL?.path ?? "Pronto • Arraste ou abra um PDF")
                    .font(.caption)
                    .foregroundStyle(.secondary)
                    .lineLimit(1)
                    .truncationMode(.middle)
                Spacer()
                if state.pdfDocument != nil {
                    Text(state.pageDimensionsText)
                        .font(.caption.monospacedDigit())
                        .foregroundStyle(.secondary)
                    Text("Zoom: \(state.zoomPercent)%")
                        .font(.caption.monospacedDigit())
                        .foregroundStyle(.secondary)
                }
            }
            .padding(.horizontal, 12)
            .padding(.vertical, 5)
            .background(.bar)
        }
        .frame(maxWidth: .infinity, maxHeight: .infinity)
    }

    private var emptyDropView: some View {
        VStack(spacing: 14) {
            if let resURL = Bundle.main.resourceURL?.appendingPathComponent("icon.png"),
               let img = NSImage(contentsOf: resURL) {
                Image(nsImage: img)
                    .resizable()
                    .interpolation(.high)
                    .frame(width: 72, height: 72)
            } else {
                Image(systemName: "doc.text.fill")
                    .font(.system(size: 48))
                    .foregroundStyle(.secondary)
            }

            Text("Arraste um PDF para cá")
                .font(.title3.weight(.semibold))
            Text("ou clique em Abrir PDF (⌘O) para posicionar sua assinatura no \(AppMetadata.appName)")
                .font(.callout)
                .foregroundStyle(.secondary)
                .multilineTextAlignment(.center)
                .frame(maxWidth: 320)

            Button("Abrir PDF...") {
                state.openPDFPanel()
            }
            .buttonStyle(.borderedProminent)
            .controlSize(.large)
        }
        .padding(32)
        .frame(maxWidth: .infinity, maxHeight: .infinity)
        .background(Color(nsColor: NSColor(calibratedRed: 0.12, green: 0.14, blue: 0.17, alpha: 1.0)))
        .foregroundStyle(.white)
    }

    private var rightInspectorPane: some View {
        VStack(spacing: 0) {
            ScrollView(.vertical) {
                VStack(alignment: .leading, spacing: 12) {
                    certificateCard
                    positioningCard
                    appearanceCard
                }
                .padding(12)
            }

            Divider()

            VStack(spacing: 0) {
                Button {
                    state.signCurrentPDF()
                } label: {
                    Text(state.isTestMode ? "Assinar PDF (Modo de Teste)" : "Assinar PDF com SerproID")
                        .font(.headline)
                        .frame(maxWidth: .infinity)
                        .padding(.vertical, 6)
                }
                .buttonStyle(.borderedProminent)
                .controlSize(.large)
                .disabled(state.isSigning || state.pdfDocument == nil)
            }
            .padding(12)
            .background(.windowBackground)
        }
        .frame(width: 340)
        .background(.windowBackground)
    }

    private var certificateCard: some View {
        GroupBox {
            VStack(alignment: .leading, spacing: 8) {
                if state.isTestMode {
                    HStack {
                        Text("Certificado de Teste Local (RSA-2048)")
                            .font(.callout)
                            .lineLimit(1)
                            .truncationMode(.tail)
                        Spacer()
                    }
                    .padding(.horizontal, 8)
                    .padding(.vertical, 5)
                    .background(RoundedRectangle(cornerRadius: 6).fill(Color.secondary.opacity(0.12)))
                } else {
                    HStack(spacing: 6) {
                        Picker("", selection: $state.selectedCertIdHex) {
                            if state.certificates.isEmpty {
                                Text("Nenhum certificado").tag("")
                            } else {
                                ForEach(state.certificates) { cert in
                                    Text(cert.displayLabel).tag(cert.certIdHex)
                                }
                            }
                        }
                        .labelsHidden()
                        .frame(maxWidth: .infinity)
                        .help(state.certificates.first(where: { $0.certIdHex == state.selectedCertIdHex })?.displayLabel ?? "")

                        Button {
                            state.refreshCertificates()
                        } label: {
                            Image(systemName: "arrow.clockwise")
                        }
                        .help("Atualizar certificados do SerproID")
                    }
                }

                HStack(alignment: .top, spacing: 6) {
                    Circle()
                        .fill(statusColor)
                        .frame(width: 8, height: 8)
                        .padding(.top, 4)
                    Text(state.certStatusText)
                        .font(.caption)
                        .foregroundStyle(statusColor)
                        .fixedSize(horizontal: false, vertical: true)
                }
            }
            .padding(.top, 4)
        } label: {
            Label("1. Certificado Digital", systemImage: "checkmark.seal")
                .font(.subheadline.weight(.semibold))
        }
    }

    private var statusColor: Color {
        switch state.certStatusLevel {
        case .ready: return .green
        case .warning, .testMode: return .orange
        case .error: return .red
        case .loading: return .secondary
        }
    }

    private var positioningCard: some View {
        GroupBox {
            VStack(alignment: .leading, spacing: 8) {
                Toggle("Assinatura visível no documento", isOn: $state.isVisible)

                Grid(alignment: .leading, horizontalSpacing: 8, verticalSpacing: 6) {
                    GridRow {
                        Text("Página:").font(.callout).foregroundStyle(.secondary)
                        TextField(
                            "",
                            value: Binding(
                                get: { state.currentPageIndex + 1 },
                                set: { state.goToPage($0 - 1) }
                            ),
                            formatter: intFormatter
                        )
                        .textFieldStyle(.roundedBorder)
                        .disabled(!state.isVisible || state.pdfDocument == nil)
                        Color.clear.frame(height: 1)
                        Color.clear.frame(height: 1)
                    }
                    GridRow {
                        Text("X (pt):").font(.callout).foregroundStyle(.secondary)
                        TextField(
                            "",
                            value: Binding(
                                get: { state.signatureBox.x0 },
                                set: { state.updateBoxFromFields(x0: $0) }
                            ),
                            formatter: numberFormatter
                        )
                        .textFieldStyle(.roundedBorder)
                        .disabled(!state.isVisible || state.pdfDocument == nil)

                        Text("Y (pt):").font(.callout).foregroundStyle(.secondary)
                        TextField(
                            "",
                            value: Binding(
                                get: { state.signatureBox.y0 },
                                set: { state.updateBoxFromFields(y0: $0) }
                            ),
                            formatter: numberFormatter
                        )
                        .textFieldStyle(.roundedBorder)
                        .disabled(!state.isVisible || state.pdfDocument == nil)
                    }
                    GridRow {
                        Text("Largura:").font(.callout).foregroundStyle(.secondary)
                        TextField(
                            "",
                            value: Binding(
                                get: { state.signatureBox.width },
                                set: { state.updateBoxFromFields(width: $0) }
                            ),
                            formatter: numberFormatter
                        )
                        .textFieldStyle(.roundedBorder)
                        .disabled(!state.isVisible || state.pdfDocument == nil)

                        Text("Altura:").font(.callout).foregroundStyle(.secondary)
                        TextField(
                            "",
                            value: Binding(
                                get: { state.signatureBox.height },
                                set: { state.updateBoxFromFields(height: $0) }
                            ),
                            formatter: numberFormatter
                        )
                        .textFieldStyle(.roundedBorder)
                        .disabled(!state.isVisible || state.pdfDocument == nil)
                    }
                }

                HStack(spacing: 6) {
                    Button("Inf. Centro") { state.applyPreset(.bottomCenter) }
                        .frame(maxWidth: .infinity)
                    Button("Inf. Direita") { state.applyPreset(.bottomRight) }
                        .frame(maxWidth: .infinity)
                    Button("Centro") { state.applyPreset(.middleCenter) }
                        .frame(maxWidth: .infinity)
                }
                .controlSize(.small)
                .disabled(!state.isVisible || state.pdfDocument == nil)

                Text("Arraste ou redimensione pelos 4 cantos diretamente sobre o PDF.")
                    .font(.caption2)
                    .foregroundStyle(.secondary)
            }
            .padding(.top, 4)
        } label: {
            Label("2. Posicionamento na Página", systemImage: "viewfinder")
                .font(.subheadline.weight(.semibold))
        }
    }

    private var appearanceCard: some View {
        GroupBox {
            VStack(alignment: .leading, spacing: 8) {
                HStack(spacing: 8) {
                    logoThumbnail
                    Text(state.logoURL?.lastPathComponent ?? "Logo opcional (PNG/JPG)")
                        .font(.callout)
                        .foregroundStyle(state.logoURL == nil ? .secondary : .primary)
                        .lineLimit(1)
                        .truncationMode(.middle)
                    Spacer()
                }

                HStack(spacing: 6) {
                    Button("Escolher logo...") { state.chooseLogoPanel() }
                        .frame(maxWidth: .infinity)
                    Button("Limpar") { state.clearLogo() }
                        .disabled(state.logoURL == nil)
                }
                .controlSize(.small)

                VStack(alignment: .leading, spacing: 4) {
                    Text("Linha extra").font(.caption).foregroundStyle(.secondary)
                    TextField("Certificado ICP-Brasil (SerproID)", text: $state.extraLine)
                        .textFieldStyle(.roundedBorder)
                }
                VStack(alignment: .leading, spacing: 4) {
                    Text("Motivo").font(.caption).foregroundStyle(.secondary)
                    TextField("Motivo da assinatura", text: $state.reason)
                        .textFieldStyle(.roundedBorder)
                }
                VStack(alignment: .leading, spacing: 4) {
                    Text("Local").font(.caption).foregroundStyle(.secondary)
                    TextField("Ex.: Cidade - UF", text: $state.location)
                        .textFieldStyle(.roundedBorder)
                }

                Toggle("Exibir borda ao redor do carimbo", isOn: $state.showBorder)
            }
            .padding(.top, 4)
        } label: {
            Label("3. Aparência e Metadados", systemImage: "paintbrush")
                .font(.subheadline.weight(.semibold))
        }
    }

    @ViewBuilder
    private var logoThumbnail: some View {
        if let url = state.logoURL, let img = NSImage(contentsOf: url) {
            Image(nsImage: img)
                .resizable()
                .aspectRatio(contentMode: .fit)
                .frame(width: 26, height: 26)
                .background(RoundedRectangle(cornerRadius: 4).stroke(Color.secondary.opacity(0.3)))
        } else {
            RoundedRectangle(cornerRadius: 4)
                .stroke(Color.secondary.opacity(0.3))
                .frame(width: 26, height: 26)
                .overlay(Text("—").font(.caption).foregroundStyle(.secondary))
        }
    }

    private func handleDrop(providers: [NSItemProvider]) -> Bool {
        for provider in providers where provider.hasItemConformingToTypeIdentifier(UTType.fileURL.identifier) {
            provider.loadItem(forTypeIdentifier: UTType.fileURL.identifier, options: nil) { item, _ in
                guard let data = item as? Data,
                      let url = URL(dataRepresentation: data, relativeTo: nil),
                      url.pathExtension.lowercased() == "pdf" else {
                    return
                }
                Task { @MainActor in
                    state.openPDF(url: url)
                }
            }
            return true
        }
        return false
    }
}

private struct SignSuccessSheet: View {
    let result: SignResponse
    let isTestMode: Bool
    let onRevealFinder: () -> Void
    let onOpenPDF: () -> Void

    @Environment(\.dismiss) private var dismiss

    var body: some View {
        VStack(alignment: .leading, spacing: 14) {
            HStack(spacing: 10) {
                Image(systemName: "checkmark.circle.fill")
                    .font(.system(size: 32))
                    .foregroundStyle(.green)
                VStack(alignment: .leading, spacing: 2) {
                    Text("PDF assinado com sucesso")
                        .font(.headline)
                    Text(
                        isTestMode
                            ? "Assinatura gerada em Modo de Teste (sem validade jurídica)."
                            : "Assinatura digital PAdES-B / ICP-Brasil aplicada com SerproID."
                    )
                    .font(.caption)
                    .foregroundStyle(.secondary)
                }
            }

            Divider()

            VStack(alignment: .leading, spacing: 6) {
                Text("**Arquivo:** \(result.outputPath)")
                    .font(.callout)
                    .textSelection(.enabled)
                Text("**Campo:** \(result.fieldName)")
                    .font(.callout)
                Text("**Titular:** \(result.signerCn)")
                    .font(.callout)
                if let val = result.validation {
                    let trustLabel = isTestMode ? "CA de teste confiável" : "Cadeia ICP-Brasil confiável"
                    Text(
                        "**Validação offline:** íntegra=\(val.intact ? "sim" : "não"), "
                        + "válida=\(val.valid ? "sim" : "não"), "
                        + "\(trustLabel)=\(val.trusted ? "sim" : "não")"
                    )
                    .font(.callout)
                }
            }

            HStack {
                Button("Mostrar no Finder") { onRevealFinder() }
                Button("Abrir PDF") { onOpenPDF() }
                Spacer()
                Button("Fechar") { dismiss() }
                    .keyboardShortcut(.defaultAction)
                    .buttonStyle(.borderedProminent)
            }
        }
        .padding(22)
        .frame(width: 480)
    }
}
