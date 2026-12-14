#!/usr/bin/env python3
"""Gera o ícone macOS (icon.png 1024x1024 e AppIcon.icns) para o SerproID PDF Signer."""

from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (
    QColor,
    QGuiApplication,
    QImage,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QRadialGradient,
)

ROOT_DIR = Path(__file__).resolve().parent.parent
ASSETS_DIR = ROOT_DIR / "src" / "serproid_pdf_signer" / "assets"


def draw_icon(size: int = 1024) -> QImage:
    img = QImage(size, size, QImage.Format.Format_ARGB32)
    img.fill(Qt.GlobalColor.transparent)

    p = QPainter(img)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)

    # 1. Sombra externa suave do squircle macOS
    squircle_rect = QRectF(100.0, 100.0, 824.0, 824.0)
    for step in range(8, 0, -1):
        alpha = int(14 - step * 1.2)
        shadow_path = QPainterPath()
        shadow_path.addRoundedRect(
            squircle_rect.translated(0.0, step * 2.5).adjusted(-step, -step * 0.5, step, step * 1.4),
            190.0,
            190.0,
        )
        p.fillPath(shadow_path, QColor(8, 15, 34, max(2, alpha)))

    # 2. Squircle principal (gradiente azul-marinho -> cobalto)
    squircle_path = QPainterPath()
    squircle_path.addRoundedRect(squircle_rect, 185.0, 185.0)
    bg_grad = QLinearGradient(squircle_rect.topLeft(), squircle_rect.bottomRight())
    bg_grad.setColorAt(0.0, QColor("#0F172A"))
    bg_grad.setColorAt(0.52, QColor("#172B5A"))
    bg_grad.setColorAt(1.0, QColor("#1D4ED8"))
    p.fillPath(squircle_path, bg_grad)

    # Brilho sutil superior interno
    glow = QRadialGradient(QPointF(330.0, 220.0), 540.0)
    glow.setColorAt(0.0, QColor(96, 165, 250, 70))
    glow.setColorAt(1.0, QColor(29, 78, 216, 0))
    p.fillPath(squircle_path, glow)

    # Borda superior iluminada estilo Apple HIG
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.setPen(QPen(QColor(255, 255, 255, 48), 4.0))
    p.drawPath(squircle_path)

    # 3. Folha de documento PDF branca com dobra no canto superior direito
    doc_x, doc_y, doc_w, doc_h = 248.0, 206.0, 442.0, 562.0
    fold = 96.0
    r_doc = 34.0

    doc_path = QPainterPath()
    doc_path.moveTo(doc_x + r_doc, doc_y)
    doc_path.lineTo(doc_x + doc_w - fold, doc_y)
    doc_path.lineTo(doc_x + doc_w, doc_y + fold)
    doc_path.lineTo(doc_x + doc_w, doc_y + doc_h - r_doc)
    doc_path.quadTo(doc_x + doc_w, doc_y + doc_h, doc_x + doc_w - r_doc, doc_y + doc_h)
    doc_path.lineTo(doc_x + r_doc, doc_y + doc_h)
    doc_path.quadTo(doc_x, doc_y + doc_h, doc_x, doc_y + doc_h - r_doc)
    doc_path.lineTo(doc_x, doc_y + r_doc)
    doc_path.quadTo(doc_x, doc_y, doc_x + r_doc, doc_y)
    doc_path.closeSubpath()

    # Sombra sob a folha
    p.fillPath(doc_path.translated(0.0, 14.0), QColor(5, 10, 24, 95))

    doc_grad = QLinearGradient(QPointF(doc_x, doc_y), QPointF(doc_x, doc_y + doc_h))
    doc_grad.setColorAt(0.0, QColor("#FFFFFF"))
    doc_grad.setColorAt(1.0, QColor("#F1F5F9"))
    p.fillPath(doc_path, doc_grad)

    # Dobra do canto
    fold_path = QPainterPath()
    fold_path.moveTo(doc_x + doc_w - fold, doc_y)
    fold_path.lineTo(doc_x + doc_w - fold, doc_y + fold - 18.0)
    fold_path.quadTo(
        doc_x + doc_w - fold,
        doc_y + fold,
        doc_x + doc_w - fold + 18.0,
        doc_y + fold,
    )
    fold_path.lineTo(doc_x + doc_w, doc_y + fold)
    fold_path.closeSubpath()
    p.fillPath(fold_path, QColor("#CBD5E1"))

    # Faixa superior azul dentro do documento + linhas minimalistas
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor("#2563EB"))
    p.drawRoundedRect(QRectF(doc_x + 48.0, doc_y + 68.0, 180.0, 28.0), 14.0, 14.0)

    p.setBrush(QColor("#CBD5E1"))
    for idx, width_pct in enumerate((0.76, 0.68, 0.72, 0.50)):
        ly = doc_y + 144.0 + idx * 52.0
        p.drawRoundedRect(
            QRectF(doc_x + 48.0, ly, (doc_w - 96.0) * width_pct, 22.0),
            11.0,
            11.0,
        )

    # Linha de assinatura estilizada na folha
    sig_y = doc_y + 420.0
    p.setPen(QPen(QColor("#94A3B8"), 6.0, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
    p.drawLine(QPointF(doc_x + 48.0, sig_y + 38.0), QPointF(doc_x + 280.0, sig_y + 38.0))

    # Traço caligráfico azul simulando rubrica
    rubrica = QPainterPath()
    rubrica.moveTo(doc_x + 64.0, sig_y + 18.0)
    rubrica.cubicTo(
        doc_x + 110.0,
        sig_y - 36.0,
        doc_x + 138.0,
        sig_y + 34.0,
        doc_x + 184.0,
        sig_y - 6.0,
    )
    rubrica.cubicTo(
        doc_x + 210.0,
        sig_y - 28.0,
        doc_x + 230.0,
        sig_y + 16.0,
        doc_x + 264.0,
        sig_y + 6.0,
    )
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.setPen(QPen(QColor("#1D4ED8"), 12.0, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
    p.drawPath(rubrica)

    # 4. Selo de confiança criptográfico esmeralda (canto inferior direito)
    cx, cy, r_badge = 684.0, 684.0, 168.0
    badge_shadow = QPainterPath()
    badge_shadow.addEllipse(QPointF(cx, cy + 12.0), r_badge + 14.0, r_badge + 14.0)
    p.fillPath(badge_shadow, QColor(6, 16, 36, 120))

    # Anel branco externo
    ring_path = QPainterPath()
    ring_path.addEllipse(QPointF(cx, cy), r_badge + 14.0, r_badge + 14.0)
    p.fillPath(ring_path, QColor("#FFFFFF"))

    # Círculo esmeralda com gradiente
    badge_path = QPainterPath()
    badge_path.addEllipse(QPointF(cx, cy), r_badge, r_badge)
    badge_grad = QLinearGradient(QPointF(cx - r_badge, cy - r_badge), QPointF(cx + r_badge, cy + r_badge))
    badge_grad.setColorAt(0.0, QColor("#10B981"))
    badge_grad.setColorAt(1.0, QColor("#047857"))
    p.fillPath(badge_path, badge_grad)

    # Checkmark branco espesso dentro do selo
    check = QPainterPath()
    check.moveTo(cx - 64.0, cy + 6.0)
    check.lineTo(cx - 16.0, cy + 54.0)
    check.lineTo(cx + 72.0, cy - 48.0)
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.setPen(QPen(QColor("#FFFFFF"), 30.0, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
    p.drawPath(check)

    p.end()
    return img


def build_icns(png_path: Path, icns_path: Path) -> None:
    if sys.platform != "darwin":
        return
    if not shutil.which("sips") or not shutil.which("iconutil"):
        return

    with tempfile.TemporaryDirectory() as tmp:
        iconset = Path(tmp) / "AppIcon.iconset"
        iconset.mkdir()
        sizes = [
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
        for px, filename in sizes:
            target = iconset / filename
            subprocess.run(
                ["sips", "-z", str(px), str(px), str(png_path), "--out", str(target)],
                check=True,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        subprocess.run(
            ["iconutil", "-c", "icns", str(iconset), "-o", str(icns_path)],
            check=True,
        )


def main() -> int:
    app = QGuiApplication.instance() or QGuiApplication([])
    _ = app
    ASSETS_DIR.mkdir(parents=True, exist_ok=True)
    png_path = ASSETS_DIR / "icon.png"
    icns_path = ASSETS_DIR / "AppIcon.icns"

    img = draw_icon(1024)
    if not img.save(str(png_path), "PNG"):
        raise RuntimeError(f"Falha ao salvar {png_path}")
    build_icns(png_path, icns_path)
    print(f"Ícone gerado: {png_path}")
    if icns_path.exists():
        print(f"Bundle .icns gerado: {icns_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
