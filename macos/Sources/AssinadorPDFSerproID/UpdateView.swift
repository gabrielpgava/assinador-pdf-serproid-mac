import AppKit
import SwiftUI
import UpdateKit

struct UpdateView: View {
    @ObservedObject var updater: UpdateManager
    @Environment(\.dismiss) private var dismiss

    var body: some View {
        VStack(alignment: .leading, spacing: 16) {
            header

            Divider()

            contentBody
        }
        .padding(22)
        .frame(width: 470)
    }

    @ViewBuilder
    private var header: some View {
        HStack(spacing: 12) {
            if let resURL = Bundle.main.resourceURL?.appendingPathComponent("icon.png"),
               let img = NSImage(contentsOf: resURL) {
                Image(nsImage: img)
                    .resizable()
                    .interpolation(.high)
                    .frame(width: 48, height: 48)
                    .clipShape(RoundedRectangle(cornerRadius: 11, style: .continuous))
            } else {
                Image(systemName: "arrow.down.circle.fill")
                    .font(.system(size: 36))
                    .foregroundStyle(Color.accentColor)
            }

            VStack(alignment: .leading, spacing: 2) {
                Text("Atualização do \(AppMetadata.appName)")
                    .font(.headline)
                Text("Versão instalada: \(updater.currentVersion)")
                    .font(.caption)
                    .foregroundStyle(.secondary)
            }
        }
    }

    @ViewBuilder
    private var contentBody: some View {
        switch updater.state {
        case .idle, .checking:
            HStack(spacing: 10) {
                ProgressView()
                    .controlSize(.small)
                Text("Consultando releases no GitHub...")
                    .font(.callout)
            }
            .frame(maxWidth: .infinity, alignment: .leading)

            HStack {
                Spacer()
                Button("Fechar") { dismiss() }
            }

        case .upToDate(let current):
            Text("Você já está usando a versão mais recente (\(current)).")
                .font(.callout)

            HStack {
                Spacer()
                Button("Fechar") { dismiss() }
                    .keyboardShortcut(.defaultAction)
                    .buttonStyle(.borderedProminent)
            }

        case .available(let release, let asset):
            VStack(alignment: .leading, spacing: 10) {
                HStack {
                    Text("Nova versão disponível: **v\(release.displayVersion)**")
                        .font(.subheadline)
                    Spacer()
                    if let asset {
                        Text(ByteCountFormatter.string(fromByteCount: Int64(asset.size), countStyle: .file))
                            .font(.caption.monospacedDigit())
                            .foregroundStyle(.secondary)
                    }
                }

                if let title = release.name, !title.isEmpty {
                    Text(title)
                        .font(.callout.weight(.semibold))
                }

                let notes = (release.body ?? "").trimmingCharacters(in: .whitespacesAndNewlines)
                if !notes.isEmpty {
                    ScrollView {
                        Text(notes)
                            .font(.callout)
                            .frame(maxWidth: .infinity, alignment: .leading)
                            .textSelection(.enabled)
                            .padding(10)
                    }
                    .frame(height: 150)
                    .background(
                        RoundedRectangle(cornerRadius: 8, style: .continuous)
                            .fill(Color.secondary.opacity(0.08))
                    )
                }

                if !updater.canAutoInstallInPlace {
                    Text("Você está executando fora de um pacote .app gravável. Baixe a nova versão diretamente no GitHub.")
                        .font(.caption)
                        .foregroundStyle(.secondary)
                } else if asset == nil {
                    Text("Este release ainda não possui um pacote .zip ou .dmg anexado para macOS.")
                        .font(.caption)
                        .foregroundStyle(.secondary)
                }

                HStack(spacing: 8) {
                    Button("Ver no GitHub") {
                        updater.openReleaseInBrowser(release)
                    }
                    Spacer()
                    Button("Depois") {
                        dismiss()
                    }

                    if updater.canAutoInstallInPlace, asset != nil {
                        Button("Atualizar e Reiniciar") {
                            updater.downloadAndInstall(release: release, asset: asset)
                        }
                        .keyboardShortcut(.defaultAction)
                        .buttonStyle(.borderedProminent)
                    } else {
                        Button("Baixar no GitHub") {
                            updater.openReleaseInBrowser(release)
                            dismiss()
                        }
                        .keyboardShortcut(.defaultAction)
                        .buttonStyle(.borderedProminent)
                    }
                }
                .padding(.top, 4)
            }

        case .downloading(let progress, let release):
            VStack(alignment: .leading, spacing: 10) {
                Text("Baixando versão v\(release.displayVersion)...")
                    .font(.callout.weight(.medium))
                if progress > 0 {
                    ProgressView(value: progress, total: 1.0)
                    Text("\(Int((progress * 100).rounded()))% concluído")
                        .font(.caption.monospacedDigit())
                        .foregroundStyle(.secondary)
                } else {
                    ProgressView()
                        .controlSize(.small)
                }
            }

        case .installing(let status):
            HStack(spacing: 10) {
                ProgressView()
                    .controlSize(.small)
                Text(status)
                    .font(.callout)
            }

        case .error(let msg):
            VStack(alignment: .leading, spacing: 12) {
                Text(msg)
                    .font(.callout)
                    .foregroundStyle(.red)
                    .fixedSize(horizontal: false, vertical: true)

                HStack {
                    Button("Abrir Releases no GitHub") {
                        NSWorkspace.shared.open(AppMetadata.repoURL.appendingPathComponent("releases"))
                    }
                    Spacer()
                    Button("Fechar") { dismiss() }
                        .keyboardShortcut(.defaultAction)
                        .buttonStyle(.borderedProminent)
                }
            }
        }
    }
}
