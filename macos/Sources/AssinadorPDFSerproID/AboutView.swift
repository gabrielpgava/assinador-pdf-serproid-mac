import AppKit
import SwiftUI

struct AboutView: View {
    @ObservedObject var updater: UpdateManager
    @Environment(\.dismiss) private var dismiss

    private var iconImage: NSImage? {
        if let resURL = Bundle.main.resourceURL?.appendingPathComponent("icon.png"),
           let img = NSImage(contentsOf: resURL) {
            return img
        }
        return NSApp.applicationIconImage
    }

    var body: some View {
        VStack(spacing: 14) {
            if let icon = iconImage {
                Image(nsImage: icon)
                    .resizable()
                    .interpolation(.high)
                    .frame(width: 78, height: 78)
                    .clipShape(RoundedRectangle(cornerRadius: 16, style: .continuous))
            }

            VStack(spacing: 4) {
                Text(AppMetadata.appName)
                    .font(.title2.bold())
                Text("Versão \(AppMetadata.currentVersion) • macOS")
                    .font(.subheadline)
                    .foregroundStyle(.secondary)
                Text(AppMetadata.tagline)
                    .font(.callout)
                    .multilineTextAlignment(.center)
                    .padding(.top, 2)
            }

            Divider()

            VStack(spacing: 6) {
                HStack(spacing: 4) {
                    Text("Desenvolvido por")
                    Text(AppMetadata.developerName).bold()
                }
                .font(.callout)

                Link(AppMetadata.developerURL.absoluteString, destination: AppMetadata.developerURL)
                    .font(.callout)
            }

            VStack(spacing: 4) {
                HStack(spacing: 4) {
                    Text("Código-fonte:")
                        .foregroundStyle(.secondary)
                    Link(AppMetadata.repoDisplayName, destination: AppMetadata.repoURL)
                }
                .font(.caption)

                HStack(spacing: 4) {
                    Text("Licença:")
                        .foregroundStyle(.secondary)
                    Link(AppMetadata.licenseName, destination: AppMetadata.licenseURL)
                }
                .font(.caption)

                Text(AppMetadata.copyright)
                    .font(.caption2)
                    .foregroundStyle(.secondary)
                    .padding(.top, 2)
            }

            HStack(spacing: 8) {
                Button("Atualizações...") {
                    Task {
                        await updater.checkForUpdates(manual: true)
                    }
                }
                .buttonStyle(.bordered)

                Spacer()

                Link("Visitar \(AppMetadata.developerName)", destination: AppMetadata.developerURL)
                    .buttonStyle(.bordered)
                Button("Fechar") {
                    dismiss()
                }
                .keyboardShortcut(.defaultAction)
                .buttonStyle(.borderedProminent)
            }
            .padding(.top, 4)
        }
        .padding(24)
        .frame(width: 430)
    }
}
