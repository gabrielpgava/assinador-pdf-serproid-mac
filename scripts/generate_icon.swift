#!/usr/bin/env swift
import AppKit
import Foundation

// Gera icon.png (1024x1024) e AppIcon.icns usando apenas AppKit / CoreGraphics nativos do macOS.

let scriptURL = URL(fileURLWithPath: CommandLine.arguments[0]).standardizedFileURL
let rootDir = scriptURL.deletingLastPathComponent().deletingLastPathComponent()
let assetsDir = rootDir.appendingPathComponent("src/serproid_pdf_signer/assets", isDirectory: true)
try FileManager.default.createDirectory(at: assetsDir, withIntermediateDirectories: true)

let size = 1024
guard let rep = NSBitmapImageRep(
    bitmapDataPlanes: nil,
    pixelsWide: size,
    pixelsHigh: size,
    bitsPerSample: 8,
    samplesPerPixel: 4,
    hasAlpha: true,
    isPlanar: false,
    colorSpaceName: .deviceRGB,
    bytesPerRow: 0,
    bitsPerPixel: 0
) else {
    fatalError("Falha ao criar NSBitmapImageRep")
}

NSGraphicsContext.saveGraphicsState()
let nsCtx = NSGraphicsContext(bitmapImageRep: rep)!
NSGraphicsContext.current = nsCtx
let ctx = nsCtx.cgContext
ctx.setAllowsAntialiasing(true)
ctx.setShouldAntialias(true)

// Coordenadas top-left para facilitar o desenho preciso
ctx.translateBy(x: 0, y: CGFloat(size))
ctx.scaleBy(x: 1, y: -1)

func color(_ hex: UInt32, alpha: CGFloat = 1.0) -> NSColor {
    let r = CGFloat((hex >> 16) & 0xFF) / 255.0
    let g = CGFloat((hex >> 8) & 0xFF) / 255.0
    let b = CGFloat(hex & 0xFF) / 255.0
    return NSColor(calibratedRed: r, green: g, blue: b, alpha: alpha)
}

// 1. Sombra do squircle
let squircleRect = CGRect(x: 100, y: 100, width: 824, height: 824)
for step in stride(from: 8, through: 1, by: -1) {
    let f = CGFloat(step)
    let r = squircleRect.offsetBy(dx: 0, dy: f * 2.5).insetBy(dx: -f, dy: -f)
    let path = NSBezierPath(roundedRect: r, xRadius: 190, yRadius: 190)
    color(0x080F22, alpha: max(0.01, (14.0 - f * 1.2) / 255.0)).setFill()
    path.fill()
}

// 2. Squircle principal com gradiente
let squirclePath = NSBezierPath(roundedRect: squircleRect, xRadius: 185, yRadius: 185)
ctx.saveGState()
squirclePath.addClip()
let bgGrad = NSGradient(colors: [color(0x0F172A), color(0x172B5A), color(0x1D4ED8)])!
bgGrad.draw(in: squircleRect, angle: -45)
ctx.restoreGState()

color(0xFFFFFF, alpha: 0.19).setStroke()
squirclePath.lineWidth = 4
squirclePath.stroke()

// 3. Folha PDF branca com dobra no canto superior direito
let docX: CGFloat = 248
let docY: CGFloat = 206
let docW: CGFloat = 442
let docH: CGFloat = 562
let fold: CGFloat = 96
let rDoc: CGFloat = 34

let docPath = NSBezierPath()
docPath.move(to: CGPoint(x: docX + rDoc, y: docY))
docPath.line(to: CGPoint(x: docX + docW - fold, y: docY))
docPath.line(to: CGPoint(x: docX + docW, y: docY + fold))
docPath.line(to: CGPoint(x: docX + docW, y: docY + docH - rDoc))
docPath.curve(
    to: CGPoint(x: docX + docW - rDoc, y: docY + docH),
    controlPoint1: CGPoint(x: docX + docW, y: docY + docH),
    controlPoint2: CGPoint(x: docX + docW, y: docY + docH)
)
docPath.line(to: CGPoint(x: docX + rDoc, y: docY + docH))
docPath.curve(
    to: CGPoint(x: docX, y: docY + docH - rDoc),
    controlPoint1: CGPoint(x: docX, y: docY + docH),
    controlPoint2: CGPoint(x: docX, y: docY + docH)
)
docPath.line(to: CGPoint(x: docX, y: docY + rDoc))
docPath.curve(
    to: CGPoint(x: docX + rDoc, y: docY),
    controlPoint1: CGPoint(x: docX, y: docY),
    controlPoint2: CGPoint(x: docX, y: docY)
)
docPath.close()

// Sombra sob a folha
let docShadow = docPath.copy() as! NSBezierPath
docShadow.transform(using: AffineTransform(translationByX: 0, byY: 14))
color(0x050A18, alpha: 0.37).setFill()
docShadow.fill()

ctx.saveGState()
docPath.addClip()
let docGrad = NSGradient(colors: [color(0xFFFFFF), color(0xF1F5F9)])!
docGrad.draw(in: CGRect(x: docX, y: docY, width: docW, height: docH), angle: -90)
ctx.restoreGState()

// Dobra do canto
let foldPath = NSBezierPath()
foldPath.move(to: CGPoint(x: docX + docW - fold, y: docY))
foldPath.line(to: CGPoint(x: docX + docW - fold, y: docY + fold - 18))
foldPath.curve(
    to: CGPoint(x: docX + docW - fold + 18, y: docY + fold),
    controlPoint1: CGPoint(x: docX + docW - fold, y: docY + fold),
    controlPoint2: CGPoint(x: docX + docW - fold, y: docY + fold)
)
foldPath.line(to: CGPoint(x: docX + docW, y: docY + fold))
foldPath.close()
color(0xCBD5E1).setFill()
foldPath.fill()

// Faixa azul + linhas
color(0x2563EB).setFill()
NSBezierPath(roundedRect: CGRect(x: docX + 48, y: docY + 68, width: 180, height: 28), xRadius: 14, yRadius: 14).fill()

color(0xCBD5E1).setFill()
for (idx, pct) in [0.76, 0.68, 0.72, 0.50].enumerated() {
    let ly = docY + 144 + CGFloat(idx) * 52
    NSBezierPath(
        roundedRect: CGRect(x: docX + 48, y: ly, width: (docW - 96) * pct, height: 22),
        xRadius: 11,
        yRadius: 11
    ).fill()
}

// Linha e rubrica azul
let sigY = docY + 420
let baseLine = NSBezierPath()
baseLine.move(to: CGPoint(x: docX + 48, y: sigY + 38))
baseLine.line(to: CGPoint(x: docX + 280, y: sigY + 38))
baseLine.lineCapStyle = .round
baseLine.lineWidth = 6
color(0x94A3B8).setStroke()
baseLine.stroke()

let rubrica = NSBezierPath()
rubrica.move(to: CGPoint(x: docX + 64, y: sigY + 18))
rubrica.curve(
    to: CGPoint(x: docX + 184, y: sigY - 6),
    controlPoint1: CGPoint(x: docX + 110, y: sigY - 36),
    controlPoint2: CGPoint(x: docX + 138, y: sigY + 34)
)
rubrica.curve(
    to: CGPoint(x: docX + 264, y: sigY + 6),
    controlPoint1: CGPoint(x: docX + 210, y: sigY - 28),
    controlPoint2: CGPoint(x: docX + 230, y: sigY + 16)
)
rubrica.lineCapStyle = .round
rubrica.lineJoinStyle = .round
rubrica.lineWidth = 12
color(0x1D4ED8).setStroke()
rubrica.stroke()

// 4. Selo esmeralda de confiança
let cx: CGFloat = 684
let cy: CGFloat = 684
let rBadge: CGFloat = 168

let badgeShadow = NSBezierPath(ovalIn: CGRect(x: cx - (rBadge + 14), y: cy + 12 - (rBadge + 14), width: (rBadge + 14) * 2, height: (rBadge + 14) * 2))
color(0x061024, alpha: 0.47).setFill()
badgeShadow.fill()

let whiteRing = NSBezierPath(ovalIn: CGRect(x: cx - (rBadge + 14), y: cy - (rBadge + 14), width: (rBadge + 14) * 2, height: (rBadge + 14) * 2))
color(0xFFFFFF).setFill()
whiteRing.fill()

let badgeRect = CGRect(x: cx - rBadge, y: cy - rBadge, width: rBadge * 2, height: rBadge * 2)
let badgePath = NSBezierPath(ovalIn: badgeRect)
ctx.saveGState()
badgePath.addClip()
let badgeGrad = NSGradient(colors: [color(0x10B981), color(0x047857)])!
badgeGrad.draw(in: badgeRect, angle: -45)
ctx.restoreGState()

let check = NSBezierPath()
check.move(to: CGPoint(x: cx - 64, y: cy + 6))
check.line(to: CGPoint(x: cx - 16, y: cy + 54))
check.line(to: CGPoint(x: cx + 72, y: cy - 48))
check.lineCapStyle = .round
check.lineJoinStyle = .round
check.lineWidth = 30
color(0xFFFFFF).setStroke()
check.stroke()

NSGraphicsContext.restoreGraphicsState()

let pngURL = assetsDir.appendingPathComponent("icon.png")
guard let pngData = rep.representation(using: .png, properties: [:]) else {
    fatalError("Falha ao codificar PNG")
}
try pngData.write(to: pngURL)

// Gerar AppIcon.icns com sips + iconutil
let icnsURL = assetsDir.appendingPathComponent("AppIcon.icns")
let tmpDir = FileManager.default.temporaryDirectory.appendingPathComponent("serproid-iconset-\(UUID().uuidString)")
let iconsetDir = tmpDir.appendingPathComponent("AppIcon.iconset", isDirectory: true)
try FileManager.default.createDirectory(at: iconsetDir, withIntermediateDirectories: true)
defer { try? FileManager.default.removeItem(at: tmpDir) }

let specs: [(Int, String)] = [
    (16, "icon_16x16.png"),
    (32, "icon_16x16@2x.png"),
    (32, "icon_32x32.png"),
    (64, "icon_32x32@2x.png"),
    (128, "icon_128x128.png"),
    (256, "icon_128x128@2x.png"),
    (256, "icon_256x256.png"),
    (512, "icon_256x256@2x.png"),
    (512, "icon_512x512.png"),
    (1024, "icon_512x512@2x.png"),
]
for (px, name) in specs {
    let p = Process()
    p.executableURL = URL(fileURLWithPath: "/usr/bin/sips")
    p.arguments = ["-z", "\(px)", "\(px)", pngURL.path, "--out", iconsetDir.appendingPathComponent(name).path]
    p.standardOutput = Pipe()
    p.standardError = Pipe()
    try p.run()
    p.waitUntilExit()
}

let iconutil = Process()
iconutil.executableURL = URL(fileURLWithPath: "/usr/bin/iconutil")
iconutil.arguments = ["-c", "icns", iconsetDir.path, "-o", icnsURL.path]
try iconutil.run()
iconutil.waitUntilExit()
if iconutil.terminationStatus != 0 {
    exit(iconutil.terminationStatus)
}
print("Ícone gerado em \(pngURL.path) e \(icnsURL.path)")
