// swift-tools-version: 5.9
import PackageDescription

let package = Package(
    name: "SerproIDPDFSigner",
    platforms: [
        .macOS(.v14),
    ],
    products: [
        .executable(name: "SerproIDPDFSigner", targets: ["SerproIDPDFSigner"]),
    ],
    targets: [
        .executableTarget(
            name: "SerproIDPDFSigner",
            path: "Sources/SerproIDPDFSigner"
        ),
    ]
)
