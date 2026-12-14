import AppKit
import PDFKit
import SwiftUI

private enum DragMode {
    case move
    case nw
    case ne
    case sw
    case se
}

final class SignatureOverlayNSView: NSView {
    weak var pdfView: PDFView?
    var signatureBox: SignatureBox = SignatureBox(page: 0, x0: 137, y0: 90, x1: 457, y1: 156)
    var isSignatureVisible: Bool = true
    var signerCN: String = "Assinante SerproID"
    var extraLine: String = "Certificado ICP-Brasil (SerproID)"
    var logoImage: NSImage?
    var showBorder: Bool = true
    var onBoxChanged: ((SignatureBox) -> Void)?

    private let handleSize: CGFloat = 9.0
    private let minWidthPt: Double = 120.0
    private let minHeightPt: Double = 40.0

    private var dragMode: DragMode?
    private var dragStartPDFPoint: CGPoint = .zero
    private var dragStartBox: SignatureBox = SignatureBox(page: 0, x0: 0, y0: 0, x1: 120, y1: 40)
    private var isHovered: Bool = false

    override init(frame frameRect: NSRect) {
        super.init(frame: frameRect)
        wantsLayer = true
    }

    required init?(coder: NSCoder) {
        fatalError("init(coder:) has not been implemented")
    }

    override func hitTest(_ point: NSPoint) -> NSView? {
        guard isSignatureVisible, !isHidden else { return nil }
        let local = convert(point, from: superview)
        return hitMode(at: local) != nil ? self : nil
    }

    override func updateTrackingAreas() {
        super.updateTrackingAreas()
        for area in trackingAreas {
            removeTrackingArea(area)
        }
        let area = NSTrackingArea(
            rect: bounds,
            options: [.mouseMoved, .mouseEnteredAndExited, .activeInKeyWindow, .inVisibleRect],
            owner: self,
            userInfo: nil
        )
        addTrackingArea(area)
    }

    private func currentOverlayRect() -> CGRect? {
        guard let pdfView, let page = pdfView.currentPage else { return nil }
        let crop = page.bounds(for: .cropBox)
        let pageRect = CGRect(
            x: crop.origin.x + signatureBox.x0,
            y: crop.origin.y + signatureBox.y0,
            width: signatureBox.width,
            height: signatureBox.height
        )
        let viewRect = pdfView.convert(pageRect, from: page)
        return pdfView.convert(viewRect, to: self)
    }

    private func handleRects(for boxRect: CGRect) -> [(mode: DragMode, rect: CGRect)] {
        let s = handleSize
        let half = s / 2.0
        return [
            (.nw, CGRect(x: boxRect.minX - half, y: boxRect.maxY - half, width: s, height: s)),
            (.ne, CGRect(x: boxRect.maxX - half, y: boxRect.maxY - half, width: s, height: s)),
            (.sw, CGRect(x: boxRect.minX - half, y: boxRect.minY - half, width: s, height: s)),
            (.se, CGRect(x: boxRect.maxX - half, y: boxRect.minY - half, width: s, height: s)),
        ]
    }

    private func hitMode(at localPoint: CGPoint) -> DragMode? {
        guard let boxRect = currentOverlayRect() else { return nil }
        for (mode, hRect) in handleRects(for: boxRect) {
            if hRect.insetBy(dx: -4, dy: -4).contains(localPoint) {
                return mode
            }
        }
        if boxRect.contains(localPoint) {
            return .move
        }
        return nil
    }

    override func resetCursorRects() {
        discardCursorRects()
        guard isSignatureVisible, let boxRect = currentOverlayRect() else { return }
        addCursorRect(boxRect, cursor: dragMode == .move ? .closedHand : .openHand)
        for (_, hRect) in handleRects(for: boxRect) {
            addCursorRect(hRect.insetBy(dx: -3, dy: -3), cursor: .crosshair)
        }
    }

    override func mouseMoved(with event: NSEvent) {
        let local = convert(event.locationInWindow, from: nil)
        let mode = hitMode(at: local)
        let nextHover = mode != nil
        if nextHover != isHovered {
            isHovered = nextHover
            needsDisplay = true
        }
        switch mode {
        case .nw, .ne, .sw, .se:
            NSCursor.crosshair.set()
        case .move:
            NSCursor.openHand.set()
        case nil:
            NSCursor.arrow.set()
        }
    }

    override func mouseExited(with event: NSEvent) {
        if isHovered {
            isHovered = false
            needsDisplay = true
        }
        NSCursor.arrow.set()
    }

    private func pdfPoint(from event: NSEvent) -> (CGPoint, PDFPage, CGRect)? {
        guard let pdfView, let page = pdfView.currentPage else { return nil }
        let ptInPdfView = pdfView.convert(event.locationInWindow, from: nil)
        let ptOnPage = pdfView.convert(ptInPdfView, to: page)
        let crop = page.bounds(for: .cropBox)
        return (CGPoint(x: ptOnPage.x - crop.origin.x, y: ptOnPage.y - crop.origin.y), page, crop)
    }

    override func mouseDown(with event: NSEvent) {
        let local = convert(event.locationInWindow, from: nil)
        guard isSignatureVisible, let mode = hitMode(at: local), let (pt, _, _) = pdfPoint(from: event) else {
            super.mouseDown(with: event)
            return
        }
        dragMode = mode
        dragStartPDFPoint = pt
        dragStartBox = signatureBox
        if mode == .move {
            NSCursor.closedHand.set()
        } else {
            NSCursor.crosshair.set()
        }
        needsDisplay = true
    }

    override func mouseDragged(with event: NSEvent) {
        guard let mode = dragMode, let (pt, _, crop) = pdfPoint(from: event) else {
            super.mouseDragged(with: event)
            return
        }

        let dx = Double(pt.x - dragStartPDFPoint.x)
        let dy = Double(pt.y - dragStartPDFPoint.y)
        let pageSize = crop.size
        let maxW = Double(pageSize.width)
        let maxH = Double(pageSize.height)

        var x0 = dragStartBox.x0
        var y0 = dragStartBox.y0
        var x1 = dragStartBox.x1
        var y1 = dragStartBox.y1

        switch mode {
        case .move:
            let w = dragStartBox.width
            let h = dragStartBox.height
            x0 = min(max(0.0, dragStartBox.x0 + dx), max(0.0, maxW - w))
            y0 = min(max(0.0, dragStartBox.y0 + dy), max(0.0, maxH - h))
            x1 = x0 + w
            y1 = y0 + h
        case .nw:
            x0 = max(0.0, min(dragStartBox.x0 + dx, dragStartBox.x1 - minWidthPt))
            y1 = min(maxH, max(dragStartBox.y1 + dy, dragStartBox.y0 + minHeightPt))
        case .ne:
            x1 = min(maxW, max(dragStartBox.x1 + dx, dragStartBox.x0 + minWidthPt))
            y1 = min(maxH, max(dragStartBox.y1 + dy, dragStartBox.y0 + minHeightPt))
        case .sw:
            x0 = max(0.0, min(dragStartBox.x0 + dx, dragStartBox.x1 - minWidthPt))
            y0 = max(0.0, min(dragStartBox.y0 + dy, dragStartBox.y1 - minHeightPt))
        case .se:
            x1 = min(maxW, max(dragStartBox.x1 + dx, dragStartBox.x0 + minWidthPt))
            y0 = max(0.0, min(dragStartBox.y0 + dy, dragStartBox.y1 - minHeightPt))
        }

        let updated = SignatureBox(
            page: dragStartBox.page,
            x0: x0,
            y0: y0,
            x1: x1,
            y1: y1
        ).clamped(pageSize: pageSize, minWidth: minWidthPt, minHeight: minHeightPt)

        signatureBox = updated
        needsDisplay = true
        onBoxChanged?(updated)
    }

    override func mouseUp(with event: NSEvent) {
        if dragMode != nil {
            dragMode = nil
            NSCursor.openHand.set()
            needsDisplay = true
            window?.invalidateCursorRects(for: self)
        } else {
            super.mouseUp(with: event)
        }
    }

    override func draw(_ dirtyRect: NSRect) {
        super.draw(dirtyRect)
        guard isSignatureVisible, let boxRect = currentOverlayRect(), boxRect.width > 4, boxRect.height > 4 else {
            return
        }

        let active = isHovered || dragMode != nil
        let cardPath = NSBezierPath(roundedRect: boxRect, xRadius: 4, yRadius: 4)
        NSColor(calibratedWhite: 1.0, alpha: active ? 0.94 : 0.89).setFill()
        cardPath.fill()

        if showBorder {
            let strokeColor = active
                ? NSColor(calibratedRed: 0.15, green: 0.39, blue: 0.92, alpha: 1.0)
                : NSColor(calibratedRed: 0.28, green: 0.36, blue: 0.54, alpha: 0.95)
            strokeColor.setStroke()
            cardPath.lineWidth = 1.5
            cardPath.stroke()
        } else {
            NSColor(calibratedRed: 0.28, green: 0.36, blue: 0.54, alpha: 0.72).setStroke()
            cardPath.lineWidth = 1.2
            let pattern: [CGFloat] = [5, 3]
            cardPath.setLineDash(pattern, count: 2, phase: 0)
            cardPath.stroke()
        }

        // Conteúdo interno proporcional ao zoom na tela
        let scaleFactor = max(0.4, boxRect.width / max(1.0, CGFloat(signatureBox.width)))
        let pad = (signatureBox.height < 56 ? 6.0 : 8.0) * scaleFactor
        var textLeft = boxRect.minX + pad

        if let logoImage {
            let logoSlot = max(18.0, min(boxRect.height - 2 * pad, boxRect.width * 0.22))
            let logoBox = CGRect(
                x: boxRect.minX + pad,
                y: boxRect.minY + (boxRect.height - logoSlot) / 2.0,
                width: logoSlot,
                height: logoSlot
            )
            let imgSize = logoImage.size
            if imgSize.width > 0 && imgSize.height > 0 {
                let ratio = min(logoBox.width / imgSize.width, logoBox.height / imgSize.height)
                let drawW = imgSize.width * ratio
                let drawH = imgSize.height * ratio
                let drawRect = CGRect(
                    x: logoBox.minX + (logoBox.width - drawW) / 2.0,
                    y: logoBox.minY + (logoBox.height - drawH) / 2.0,
                    width: drawW,
                    height: drawH
                )
                logoImage.draw(in: drawRect, from: .zero, operation: .sourceOver, fraction: 1.0)
            }
            textLeft = logoBox.maxX + 8.0 * scaleFactor
        }

        let textMaxW = max(16.0, boxRect.maxX - textLeft - pad)
        let textMaxH = max(12.0, boxRect.height - 8.0 * scaleFactor)
        let baseFontPt: CGFloat = (signatureBox.height < 52 || signatureBox.width < 220) ? 7.0 : 8.0
        let font = NSFont.systemFont(ofSize: max(6.0, baseFontPt * scaleFactor), weight: .regular)

        let formatter = DateFormatter()
        formatter.dateFormat = "dd/MM/yyyy HH:mm"
        var lines = ["Assinado digitalmente por:", signerCN]
        let trimmedExtra = extraLine.trimmingCharacters(in: .whitespacesAndNewlines)
        if !trimmedExtra.isEmpty {
            lines.append(trimmedExtra)
        }
        lines.append("Data: \(formatter.string(from: Date()))")

        let paragraph = NSMutableParagraphStyle()
        paragraph.lineBreakMode = .byWordWrapping
        let attrs: [NSAttributedString.Key: Any] = [
            .font: font,
            .foregroundColor: NSColor(calibratedRed: 0.10, green: 0.11, blue: 0.14, alpha: 1.0),
            .paragraphStyle: paragraph,
        ]
        let attrStr = NSAttributedString(string: lines.joined(separator: "\n"), attributes: attrs)
        let measured = attrStr.boundingRect(
            with: CGSize(width: textMaxW, height: textMaxH),
            options: [.usesLineFragmentOrigin, .usesFontLeading]
        )
        let drawY = boxRect.minY + max(2.0, (boxRect.height - min(measured.height, textMaxH)) / 2.0)
        let textRect = CGRect(
            x: textLeft,
            y: drawY,
            width: textMaxW,
            height: min(measured.height + 2.0, textMaxH)
        )
        attrStr.draw(with: textRect, options: [.usesLineFragmentOrigin, .truncatesLastVisibleLine])

        // Alças dos 4 cantos
        let handleFill = active
            ? NSColor(calibratedRed: 0.15, green: 0.39, blue: 0.92, alpha: 1.0)
            : NSColor(calibratedRed: 0.28, green: 0.36, blue: 0.54, alpha: 1.0)
        for (_, hRect) in handleRects(for: boxRect) {
            handleFill.setFill()
            NSBezierPath(rect: hRect).fill()
            NSColor.white.setStroke()
            let border = NSBezierPath(rect: hRect)
            border.lineWidth = 1.0
            border.stroke()
        }
    }
}

struct PDFCanvasView: NSViewRepresentable {
    @ObservedObject var state: AppState

    func makeCoordinator() -> Coordinator {
        Coordinator(state: state)
    }

    func makeNSView(context: Context) -> PDFView {
        let pdfView = PDFView()
        pdfView.displayMode = .singlePage
        pdfView.displayBox = .cropBox
        pdfView.displaysPageBreaks = false
        pdfView.autoScales = true
        pdfView.backgroundColor = NSColor(calibratedRed: 0.12, green: 0.14, blue: 0.17, alpha: 1.0)
        pdfView.postsBoundsChangedNotifications = true
        pdfView.postsFrameChangedNotifications = true

        let overlay = SignatureOverlayNSView(frame: pdfView.bounds)
        overlay.autoresizingMask = [.width, .height]
        overlay.pdfView = pdfView
        overlay.onBoxChanged = { newBox in
            Task { @MainActor in
                context.coordinator.isUpdatingFromOverlay = true
                state.signatureBox = newBox
                context.coordinator.isUpdatingFromOverlay = false
            }
        }
        pdfView.addSubview(overlay)

        context.coordinator.pdfView = pdfView
        context.coordinator.overlay = overlay
        context.coordinator.attachObservers(to: pdfView)
        return pdfView
    }

    func updateNSView(_ pdfView: PDFView, context: Context) {
        context.coordinator.syncFromState(pdfView: pdfView, state: state)
    }

    final class Coordinator: NSObject {
        let state: AppState
        weak var pdfView: PDFView?
        weak var overlay: SignatureOverlayNSView?
        var isUpdatingFromOverlay = false

        private var lastDocID: ObjectIdentifier?
        private var lastPageIndex: Int = -1
        private var lastActionID: UUID?
        private var lastLogoURL: URL?
        private var cachedLogoImage: NSImage?
        private var observers: [NSObjectProtocol] = []

        init(state: AppState) {
            self.state = state
        }

        deinit {
            for obs in observers {
                NotificationCenter.default.removeObserver(obs)
            }
        }

        func attachObservers(to pdfView: PDFView) {
            let center = NotificationCenter.default
            let names: [Notification.Name] = [
                .PDFViewScaleChanged,
                .PDFViewPageChanged,
                NSView.boundsDidChangeNotification,
                NSView.frameDidChangeNotification,
            ]
            for name in names {
                let target: Any? = (name == .PDFViewScaleChanged || name == .PDFViewPageChanged) ? pdfView : nil
                let obs = center.addObserver(forName: name, object: target, queue: .main) { [weak self] notif in
                    guard let self, let pdfView = self.pdfView else { return }
                    if let view = notif.object as? NSView, view !== pdfView, !view.isDescendant(of: pdfView) {
                        return
                    }
                    self.overlay?.needsDisplay = true
                    if let ov = self.overlay {
                        pdfView.window?.invalidateCursorRects(for: ov)
                    }
                    if notif.name == .PDFViewScaleChanged {
                        let pct = Int((pdfView.scaleFactor * 100.0).rounded())
                        Task { @MainActor in
                            if self.state.zoomPercent != pct {
                                self.state.zoomPercent = pct
                            }
                        }
                    }
                }
                observers.append(obs)
            }
        }

        @MainActor
        func syncFromState(pdfView: PDFView, state: AppState) {
            if let doc = state.pdfDocument {
                let docID = ObjectIdentifier(doc)
                if lastDocID != docID {
                    lastDocID = docID
                    pdfView.document = doc
                    lastPageIndex = -1
                    pdfView.autoScales = true
                }
                if lastPageIndex != state.currentPageIndex,
                   let page = doc.page(at: state.currentPageIndex) {
                    lastPageIndex = state.currentPageIndex
                    pdfView.go(to: page)
                    pdfView.autoScales = true
                    let pct = Int((pdfView.scaleFactor * 100.0).rounded())
                    if state.zoomPercent != pct {
                        state.zoomPercent = pct
                    }
                }
            } else {
                lastDocID = nil
                pdfView.document = nil
            }

            if let pending = state.pendingCanvasAction, pending.id != lastActionID {
                lastActionID = pending.id
                switch pending.action {
                case .zoomIn:
                    pdfView.autoScales = false
                    pdfView.scaleFactor = min(4.0, pdfView.scaleFactor * 1.15)
                case .zoomOut:
                    pdfView.autoScales = false
                    pdfView.scaleFactor = max(0.25, pdfView.scaleFactor / 1.15)
                case .fitToView:
                    pdfView.autoScales = true
                    if let fit = pdfView.scaleFactorForSizeToFit as CGFloat?, fit > 0 {
                        pdfView.scaleFactor = fit
                    }
                }
                let pct = Int((pdfView.scaleFactor * 100.0).rounded())
                if state.zoomPercent != pct {
                    state.zoomPercent = pct
                }
            }

            if lastLogoURL != state.logoURL {
                lastLogoURL = state.logoURL
                cachedLogoImage = state.logoURL.flatMap { NSImage(contentsOf: $0) }
            }

            if let overlay {
                if !isUpdatingFromOverlay {
                    overlay.signatureBox = state.signatureBox
                }
                overlay.isSignatureVisible = state.isVisible
                overlay.signerCN = state.currentSignerDisplayName
                overlay.extraLine = state.extraLine
                overlay.logoImage = cachedLogoImage
                overlay.showBorder = state.showBorder
                overlay.needsDisplay = true
                pdfView.window?.invalidateCursorRects(for: overlay)
            }
        }
    }
}
