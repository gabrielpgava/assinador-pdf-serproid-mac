from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Callable

import pypdfium2 as pdfium
from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QBrush, QColor, QFont, QImage, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import (
    QGraphicsDropShadowEffect,
    QGraphicsObject,
    QGraphicsPixmapItem,
    QGraphicsRectItem,
    QGraphicsScene,
    QGraphicsTextItem,
    QGraphicsView,
)

from serproid_pdf_signer.metadata import APP_NAME, asset_path
from serproid_pdf_signer.signer import SignatureBox


class SignatureRectItem(QGraphicsObject):
    """Quadro interativo arrastável e redimensionável que representa o carimbo no PDF."""

    HANDLE_SIZE = 9.0
    MIN_WIDTH = 120.0
    MIN_HEIGHT = 40.0

    def __init__(
        self,
        page_width: float,
        page_height: float,
        on_geometry_changed: Callable[[], None],
    ) -> None:
        super().__init__()
        self._page_w = page_width
        self._page_h = page_height
        self._rect = QRectF(0.0, 0.0, 320.0, 66.0)
        self._on_changed = on_geometry_changed

        self._signer_cn = "Assinante SerproID"
        self._extra_line = "Certificado ICP-Brasil (SerproID)"
        self._show_border = True
        self._logo_pixmap: QPixmap | None = None

        self._drag_mode: str | None = None
        self._press_scene_pos = QPointF()
        self._press_rect = QRectF()
        self._hovered = False

        self.setAcceptHoverEvents(True)
        self.setAcceptedMouseButtons(Qt.MouseButton.LeftButton)
        self.setZValue(10.0)

    def set_page_bounds(self, page_width: float, page_height: float) -> None:
        self._page_w = max(120.0, page_width)
        self._page_h = max(40.0, page_height)
        self.set_rect(self._rect, notify=False)

    def rect(self) -> QRectF:
        return QRectF(self._rect)

    def set_rect(self, new_rect: QRectF, *, notify: bool = True) -> None:
        w = max(self.MIN_WIDTH, min(new_rect.width(), self._page_w))
        h = max(self.MIN_HEIGHT, min(new_rect.height(), self._page_h))
        x = max(0.0, min(new_rect.x(), self._page_w - w))
        y = max(0.0, min(new_rect.y(), self._page_h - h))
        self.prepareGeometryChange()
        self._rect = QRectF(round(x, 2), round(y, 2), round(w, 2), round(h, 2))
        self.update()
        if notify:
            self._on_changed()

    def set_preview_content(
        self,
        signer_cn: str,
        extra_line: str,
        logo_path: str | None,
        show_border: bool,
    ) -> None:
        self._signer_cn = signer_cn or "Assinante SerproID"
        self._extra_line = extra_line
        self._show_border = show_border
        if logo_path and Path(logo_path).expanduser().is_file():
            pix = QPixmap(str(Path(logo_path).expanduser()))
            self._logo_pixmap = pix if not pix.isNull() else None
        else:
            self._logo_pixmap = None
        self.update()

    def boundingRect(self) -> QRectF:
        pad = self.HANDLE_SIZE
        return self._rect.adjusted(-pad, -pad, pad, pad)

    def _handles(self) -> dict[str, QRectF]:
        s = self.HANDLE_SIZE
        half = s / 2.0
        r = self._rect
        return {
            "nw": QRectF(r.left() - half, r.top() - half, s, s),
            "ne": QRectF(r.right() - half, r.top() - half, s, s),
            "sw": QRectF(r.left() - half, r.bottom() - half, s, s),
            "se": QRectF(r.right() - half, r.bottom() - half, s, s),
        }

    def _hit_test(self, pos: QPointF) -> str | None:
        for name, hrect in self._handles().items():
            if hrect.adjusted(-3, -3, 3, 3).contains(pos):
                return name
        if self._rect.contains(pos):
            return "move"
        return None

    def hoverMoveEvent(self, event) -> None:
        self._hovered = True
        hit = self._hit_test(event.pos())
        if hit in ("nw", "se"):
            self.setCursor(Qt.CursorShape.SizeFDiagCursor)
        elif hit in ("ne", "sw"):
            self.setCursor(Qt.CursorShape.SizeBDiagCursor)
        elif hit == "move":
            self.setCursor(Qt.CursorShape.OpenHandCursor)
        else:
            self.unsetCursor()
        self.update()

    def hoverLeaveEvent(self, event) -> None:
        self._hovered = False
        self.unsetCursor()
        self.update()

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            hit = self._hit_test(event.pos())
            if hit:
                self._drag_mode = hit
                self._press_scene_pos = event.scenePos()
                self._press_rect = QRectF(self._rect)
                if hit == "move":
                    self.setCursor(Qt.CursorShape.ClosedHandCursor)
                event.accept()
                return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:
        if not self._drag_mode:
            super().mouseMoveEvent(event)
            return

        dx = event.scenePos().x() - self._press_scene_pos.x()
        dy = event.scenePos().y() - self._press_scene_pos.y()
        r = QRectF(self._press_rect)

        if self._drag_mode == "move":
            r.translate(dx, dy)
            self.set_rect(r, notify=True)
            return

        left, top, right, bottom = r.left(), r.top(), r.right(), r.bottom()
        if "w" in self._drag_mode:
            left = max(0.0, min(left + dx, right - self.MIN_WIDTH))
        if "e" in self._drag_mode:
            right = min(self._page_w, max(right + dx, left + self.MIN_WIDTH))
        if "n" in self._drag_mode:
            top = max(0.0, min(top + dy, bottom - self.MIN_HEIGHT))
        if "s" in self._drag_mode:
            bottom = min(self._page_h, max(bottom + dy, top + self.MIN_HEIGHT))

        self.set_rect(QRectF(left, top, right - left, bottom - top), notify=True)

    def mouseReleaseEvent(self, event) -> None:
        if self._drag_mode:
            self._drag_mode = None
            self.setCursor(Qt.CursorShape.OpenHandCursor)
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def paint(self, painter: QPainter, option, widget=None) -> None:
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)

        r = self._rect
        card = QPainterPath()
        card.addRoundedRect(r, 4.0, 4.0)
        bg = QColor(246, 250, 255, 236) if (self._hovered or self._drag_mode) else QColor(255, 255, 255, 228)
        painter.fillPath(card, bg)

        if self._show_border:
            border_color = QColor(37, 99, 235) if (self._hovered or self._drag_mode) else QColor(72, 92, 138)
            pen = QPen(border_color, 1.5, Qt.PenStyle.SolidLine)
        else:
            pen = QPen(QColor(72, 92, 138, 170), 1.1, Qt.PenStyle.DashLine)
        painter.setPen(pen)
        painter.drawPath(card)

        pad = 6.0 if r.height() < 56 else 8.0
        text_left = r.left() + pad

        if self._logo_pixmap is not None:
            logo_slot = max(24.0, min(r.height() - 2 * pad, r.width() * 0.22))
            logo_box = QRectF(
                r.left() + pad,
                r.top() + (r.height() - logo_slot) / 2.0,
                logo_slot,
                logo_slot,
            )
            scaled = self._logo_pixmap.scaled(
                int(logo_slot * 2),
                int(logo_slot * 2),
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
            target_w = scaled.width() / 2.0
            target_h = scaled.height() / 2.0
            draw_rect = QRectF(
                logo_box.left() + (logo_box.width() - target_w) / 2.0,
                logo_box.top() + (logo_box.height() - target_h) / 2.0,
                target_w,
                target_h,
            )
            painter.drawPixmap(draw_rect, scaled, QRectF(scaled.rect()))
            text_left = logo_box.right() + 8.0

        text_rect = QRectF(
            text_left,
            r.top() + 4.0,
            max(20.0, r.right() - text_left - pad),
            max(16.0, r.height() - 8.0),
        )
        font_pt = 7 if r.height() < 52 or r.width() < 220 else 8
        font = QFont("Helvetica", font_pt)
        painter.setFont(font)
        painter.setPen(QColor(25, 28, 36))

        lines = ["Assinado digitalmente por:", self._signer_cn]
        if self._extra_line.strip():
            lines.append(self._extra_line.strip())
        lines.append(f"Data: {datetime.now().strftime('%d/%m/%Y %H:%M')}")
        painter.drawText(
            text_rect,
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter | Qt.TextFlag.TextWordWrap,
            "\n".join(lines),
        )

        handle_fill = QColor(37, 99, 235) if self._hovered or self._drag_mode else QColor(72, 92, 138)
        painter.setPen(QPen(QColor(255, 255, 255), 1.0))
        painter.setBrush(QBrush(handle_fill))
        for hrect in self._handles().values():
            painter.drawRect(hrect)

        painter.restore()


class PdfPreviewCanvas(QGraphicsView):
    """Canvas interativo com renderização Retina via pypdfium2 e caixa de assinatura."""

    boxChanged = Signal(object)
    pageChanged = Signal(int, int)
    zoomChanged = Signal(int)

    RENDER_SCALE = 2.0

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._scene = QGraphicsScene(self)
        self.setScene(self._scene)
        self.setRenderHints(
            QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform
        )
        self.setBackgroundBrush(QColor("#1E222B"))
        self.setDragMode(QGraphicsView.DragMode.NoDrag)

        self._doc: pdfium.PdfDocument | None = None
        self._page_count = 0
        self._current_page = 0
        self._page_width_pt = 595.0
        self._page_height_pt = 842.0
        self._zoom_factor = 1.0
        self._fit_mode = True

        self._page_bg_item: QGraphicsRectItem | None = None
        self._page_pixmap_item: QGraphicsPixmapItem | None = None
        self._sig_item: SignatureRectItem | None = None
        self._sig_visible = True

        self._show_empty_state()

    def _show_empty_state(self) -> None:
        self._scene.clear()
        self._page_bg_item = None
        self._page_pixmap_item = None
        self._sig_item = None
        self.resetTransform()

        card_w, card_h = 440.0, 250.0
        self._scene.setSceneRect(0.0, 0.0, card_w, card_h)
        card = self._scene.addRect(
            0.0,
            0.0,
            card_w,
            card_h,
            QPen(QColor("#3B4254"), 1.5, Qt.PenStyle.DashLine),
            QBrush(QColor("#262B36")),
        )
        card.setZValue(1.0)

        icon_file = asset_path("icon.png")
        y_cursor = 26.0
        if icon_file.is_file():
            pix = QPixmap(str(icon_file)).scaled(
                64,
                64,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
            icon_item = self._scene.addPixmap(pix)
            icon_item.setPos((card_w - pix.width()) / 2.0, y_cursor)
            icon_item.setZValue(2.0)
            y_cursor += 78.0

        title = QGraphicsTextItem("Arraste um PDF para cá")
        title.setDefaultTextColor(QColor("#F8FAFC"))
        title.setFont(QFont("Helvetica", 15, QFont.Weight.Bold))
        title_w = title.boundingRect().width()
        title.setPos((card_w - title_w) / 2.0, y_cursor)
        title.setZValue(2.0)
        self._scene.addItem(title)

        sub = QGraphicsTextItem(
            f"ou clique em Abrir PDF (⌘O) para posicionar sua assinatura no {APP_NAME}"
        )
        sub.setDefaultTextColor(QColor("#CBD5E1"))
        sub.setFont(QFont("Helvetica", 11))
        sub.setTextWidth(card_w - 48.0)
        sub_w = sub.boundingRect().width()
        sub.setPos((card_w - sub_w) / 2.0, y_cursor + 34.0)
        sub.setZValue(2.0)
        self._scene.addItem(sub)

    def close_document(self) -> None:
        if self._doc is not None:
            self._doc.close()
            self._doc = None
        self._page_count = 0
        self._current_page = 0
        self._show_empty_state()

    def page_count(self) -> int:
        return self._page_count

    def current_page(self) -> int:
        return self._current_page

    def page_size_pt(self) -> tuple[float, float]:
        return self._page_width_pt, self._page_height_pt

    def load_pdf(self, pdf_path: str | Path, initial_page: int = -1) -> None:
        if self._doc is not None:
            self._doc.close()
            self._doc = None
        doc = pdfium.PdfDocument(str(pdf_path))
        self._doc = doc
        self._page_count = len(doc)
        if self._page_count == 0:
            raise ValueError("O arquivo PDF não possui páginas.")
        target = (
            self._page_count - 1
            if initial_page < 0
            else max(0, min(initial_page, self._page_count - 1))
        )
        self.set_page(target, reset_box=True)

    def set_page(self, page_index: int, *, reset_box: bool = False) -> None:
        if self._doc is None or self._page_count == 0:
            return
        idx = max(0, min(page_index, self._page_count - 1))
        prev_box = (
            self.get_signature_box()
            if (self._sig_item is not None and not reset_box)
            else None
        )

        self._current_page = idx
        page = self._doc[idx]
        w_pt, h_pt = page.get_size()
        self._page_width_pt = float(w_pt)
        self._page_height_pt = float(h_pt)

        bitmap = page.render(scale=self.RENDER_SCALE)
        pil_img = bitmap.to_pil().convert("RGBA")
        raw_bytes = pil_img.tobytes("raw", "RGBA")
        qimg = QImage(
            raw_bytes,
            pil_img.width,
            pil_img.height,
            pil_img.width * 4,
            QImage.Format.Format_RGBA8888,
        ).copy()
        pixmap = QPixmap.fromImage(qimg)

        self._scene.clear()
        self._page_bg_item = self._scene.addRect(
            0.0,
            0.0,
            self._page_width_pt,
            self._page_height_pt,
            QPen(QColor("#111318"), 0.8),
            QBrush(QColor("#FFFFFF")),
        )
        shadow = QGraphicsDropShadowEffect()
        shadow.setBlurRadius(22.0)
        shadow.setOffset(0.0, 6.0)
        shadow.setColor(QColor(0, 0, 0, 125))
        self._page_bg_item.setGraphicsEffect(shadow)

        self._page_pixmap_item = self._scene.addPixmap(pixmap)
        self._page_pixmap_item.setScale(1.0 / self.RENDER_SCALE)
        self._page_pixmap_item.setZValue(1.0)

        self._sig_item = SignatureRectItem(
            self._page_width_pt,
            self._page_height_pt,
            on_geometry_changed=self._emit_box_changed,
        )
        self._scene.addItem(self._sig_item)
        self._sig_item.setVisible(self._sig_visible)

        self._scene.setSceneRect(
            -28.0, -28.0, self._page_width_pt + 56.0, self._page_height_pt + 56.0
        )

        if prev_box is not None:
            self.set_signature_box(
                SignatureBox(
                    page=idx,
                    x0=prev_box.x0,
                    y0=prev_box.y0,
                    x1=prev_box.x1,
                    y1=prev_box.y1,
                ),
                notify=True,
            )
        else:
            self.center_signature_box()

        if self._fit_mode:
            self.fit_to_view()
        self.pageChanged.emit(self._current_page, self._page_count)

    def _emit_box_changed(self) -> None:
        if self._sig_item is not None:
            self.boxChanged.emit(self.get_signature_box())

    def get_signature_box(self) -> SignatureBox:
        if self._sig_item is None:
            return SignatureBox(page=self._current_page, x0=137.0, y0=90.0, x1=457.0, y1=156.0)
        r = self._sig_item.rect()
        return SignatureBox.from_top_left(
            page=self._current_page,
            page_height=self._page_height_pt,
            x=r.x(),
            y=r.y(),
            w=r.width(),
            h=r.height(),
        ).clamped(self._page_width_pt, self._page_height_pt)

    def set_signature_box(self, box: SignatureBox, *, notify: bool = False) -> None:
        if self._sig_item is None:
            return
        if box.page != self._current_page and 0 <= box.page < self._page_count:
            self.set_page(box.page, reset_box=False)
        clamped = box.clamped(self._page_width_pt, self._page_height_pt)
        x, y_top, w, h = clamped.to_top_left(self._page_height_pt)
        self._sig_item.set_rect(QRectF(x, y_top, w, h), notify=notify)

    def set_signature_visible(self, visible: bool) -> None:
        self._sig_visible = visible
        if self._sig_item is not None:
            self._sig_item.setVisible(visible)

    def place_preset(self, preset: str) -> None:
        """Posiciona rapidamente o carimbo em um ponto comum da página atual."""
        if self._sig_item is None:
            return
        cur = self._sig_item.rect()
        w = min(cur.width() or 320.0, self._page_width_pt - 24.0)
        h = min(cur.height() or 66.0, self._page_height_pt - 24.0)

        if preset == "bottom_right":
            x0 = max(24.0, self._page_width_pt - w - 36.0)
            y0 = 72.0 if self._page_height_pt > 200.0 else 16.0
        elif preset == "middle_center":
            x0 = max(0.0, (self._page_width_pt - w) / 2.0)
            y0 = max(0.0, (self._page_height_pt - h) / 2.0)
        else:
            # bottom_center
            x0 = max(0.0, (self._page_width_pt - w) / 2.0)
            y0 = 90.0 if self._page_height_pt > 200.0 else max(12.0, (self._page_height_pt - h) / 2.0)

        self.set_signature_box(
            SignatureBox(page=self._current_page, x0=x0, y0=y0, x1=x0 + w, y1=y0 + h),
            notify=True,
        )

    def center_signature_box(self) -> None:
        self.place_preset("bottom_center")

    def set_preview_style(
        self,
        signer_cn: str,
        extra_line: str,
        logo_path: str | None,
        show_border: bool,
    ) -> None:
        if self._sig_item is not None:
            self._sig_item.set_preview_content(signer_cn, extra_line, logo_path, show_border)

    def set_zoom(self, factor: float) -> None:
        self._fit_mode = False
        self._zoom_factor = max(0.35, min(factor, 3.5))
        self.resetTransform()
        self.scale(self._zoom_factor, self._zoom_factor)
        self.zoomChanged.emit(int(round(self._zoom_factor * 100)))

    def zoom_in(self) -> None:
        self.set_zoom(self._zoom_factor * 1.15)

    def zoom_out(self) -> None:
        self.set_zoom(self._zoom_factor / 1.15)

    def fit_to_view(self) -> None:
        self._fit_mode = True
        if self._page_bg_item is None:
            return
        self.fitInView(self._page_bg_item, Qt.AspectRatioMode.KeepAspectRatio)
        self._zoom_factor = self.transform().m11()
        self.zoomChanged.emit(int(round(self._zoom_factor * 100)))

    def wheelEvent(self, event) -> None:
        if event.modifiers() & Qt.KeyboardModifier.ControlModifier:
            if event.angleDelta().y() > 0:
                self.zoom_in()
            elif event.angleDelta().y() < 0:
                self.zoom_out()
            event.accept()
            return
        super().wheelEvent(event)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        if self._fit_mode and self._page_bg_item is not None:
            self.fit_to_view()
