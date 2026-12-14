import AppKit
import SwiftUI

final class AppDelegate: NSObject, NSApplicationDelegate {
    weak var state: AppState?

    func applicationDidFinishLaunching(_ notification: Notification) {
        NSApp.setActivationPolicy(.regular)
        if let resURL = Bundle.main.resourceURL?.appendingPathComponent("icon.png"),
           let icon = NSImage(contentsOf: resURL) {
            NSApp.applicationIconImage = icon
        } else {
            let cwdIcon = URL(fileURLWithPath: FileManager.default.currentDirectoryPath)
                .appendingPathComponent("src/serproid_pdf_signer/assets/icon.png")
            if let icon = NSImage(contentsOf: cwdIcon) {
                NSApp.applicationIconImage = icon
            }
        }
        NSApp.activate(ignoringOtherApps: true)
    }

    func application(_ sender: NSApplication, openFile filename: String) -> Bool {
        let url = URL(fileURLWithPath: filename)
        if url.pathExtension.lowercased() == "pdf" {
            Task { @MainActor in
                state?.openPDF(url: url)
            }
            return true
        }
        return false
    }

    func application(_ application: NSApplication, open urls: [URL]) {
        if let pdf = urls.first(where: { $0.pathExtension.lowercased() == "pdf" }) {
            Task { @MainActor in
                state?.openPDF(url: pdf)
            }
        }
    }

    func applicationShouldTerminateAfterLastWindowClosed(_ sender: NSApplication) -> Bool {
        true
    }
}

@main
struct AssinadorPDFSerproIDApp: App {
    @NSApplicationDelegateAdaptor(AppDelegate.self) private var appDelegate
    @StateObject private var state: AppState
    @StateObject private var updater = UpdateManager()
    @Environment(\.openWindow) private var openWindow

    init() {
        let args = Array(CommandLine.arguments.dropFirst())
        let testMode = args.contains("--test-mode")
        let initialPath = args.first(where: { !$0.hasPrefix("-") && $0.lowercased().hasSuffix(".pdf") })
        let initialURL = initialPath.map { URL(fileURLWithPath: $0) }
        _state = StateObject(wrappedValue: AppState(initialPDF: initialURL, testMode: testMode))
    }

    var body: some Scene {
        WindowGroup(state.isTestMode ? "\(AppMetadata.appName) [Modo de Teste]" : AppMetadata.appName) {
            ContentView(state: state, updater: updater)
                .onAppear {
                    appDelegate.state = state
                    updater.checkOnLaunchIfNeeded(isTestMode: state.isTestMode)
                }
        }
        .defaultSize(width: 1120, height: 720)
        .commands {
            CommandGroup(replacing: .appInfo) {
                Button("Sobre o \(AppMetadata.appName)") {
                    openWindow(id: "about")
                }
                Button("Verificar Atualizações...") {
                    Task {
                        await updater.checkForUpdates(manual: true)
                    }
                }
                Toggle("Verificar atualizações automaticamente", isOn: $updater.autoCheckUpdates)
            }

            CommandGroup(after: .newItem) {
                Button("Abrir PDF...") {
                    state.openPDFPanel()
                }
                .keyboardShortcut("o", modifiers: .command)

                Button("Assinar PDF...") {
                    state.signCurrentPDF()
                }
                .keyboardShortcut("s", modifiers: [.command, .shift])
                .disabled(state.pdfDocument == nil || state.isSigning)
            }

            CommandGroup(replacing: .help) {
                Button("Sobre o \(AppMetadata.appName)") {
                    openWindow(id: "about")
                }
                Button("Verificar Atualizações...") {
                    Task {
                        await updater.checkForUpdates(manual: true)
                    }
                }
                Divider()
                Button("Site da \(AppMetadata.developerName)") {
                    NSWorkspace.shared.open(AppMetadata.developerURL)
                }
                Button("Repositório no GitHub") {
                    NSWorkspace.shared.open(AppMetadata.repoURL)
                }
            }
        }

        Window("Sobre o \(AppMetadata.appName)", id: "about") {
            AboutView(updater: updater)
        }
        .windowResizability(.contentSize)
    }
}
