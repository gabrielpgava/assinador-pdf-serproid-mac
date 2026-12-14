// swift-tools-version: 5.9
import PackageDescription

let package = Package(
    name: "AssinadorPDFSerproID",
    platforms: [
        .macOS(.v14),
    ],
    products: [
        .executable(name: "AssinadorPDFSerproID", targets: ["AssinadorPDFSerproID"]),
    ],
    targets: [
        .target(
            name: "UpdateKit",
            path: "Sources/UpdateKit"
        ),
        .executableTarget(
            name: "AssinadorPDFSerproID",
            dependencies: ["UpdateKit"],
            path: "Sources/AssinadorPDFSerproID"
        ),
        .testTarget(
            name: "UpdateKitTests",
            dependencies: ["UpdateKit"],
            path: "Tests/UpdateKitTests"
        ),
    ]
)
