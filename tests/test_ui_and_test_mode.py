from __future__ import annotations

from pathlib import Path

from PySide6.QtWidgets import QApplication, QLabel

from serproid_pdf_signer.app import AboutDialog, MainWindow
from serproid_pdf_signer.metadata import (
    APP_NAME,
    DEVELOPER_NAME,
    DEVELOPER_URL,
    asset_path,
)
from serproid_pdf_signer.signer import SignatureConfig, sign_pdf_with_signer
from serproid_pdf_signer.test_mode import prepare_test_mode


def test_metadata_and_bundled_icons():
    assert APP_NAME == "SerproID PDF Signer"
    assert DEVELOPER_NAME == "Ideal Opposite"
    assert DEVELOPER_URL == "https://idealopposite.com"
    assert asset_path("icon.png").is_file()
    assert asset_path("AppIcon.icns").is_file()


def test_test_mode_prepares_pdf_and_signs_offline(tmp_path: Path):
    ctx = prepare_test_mode()
    assert ctx.sample_pdf.is_file()
    out_pdf = tmp_path / "signed_test.pdf"
    res = sign_pdf_with_signer(
        ctx.sample_pdf,
        out_pdf,
        ctx.load_signer(),
        SignatureConfig(visible=True),
        signer_cn=ctx.signer_cn,
        chain_files=[ctx.cert_pem],
    )
    assert res.output_path.is_file()
    assert res.validation is not None
    assert res.validation.intact and res.validation.valid and res.validation.trusted


def test_about_dialog_and_main_window_test_mode(monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    app = QApplication.instance() or QApplication([])
    _ = app

    about = AboutDialog()
    labels_text = " ".join(lbl.text() for lbl in about.findChildren(QLabel))
    assert "Ideal Opposite" in labels_text
    assert "https://idealopposite.com" in labels_text
    assert "PolyForm Shield" in labels_text
    about.close()

    win = MainWindow(test_mode=True)
    assert APP_NAME in win.windowTitle()
    assert "Modo de Teste" in win.windowTitle()
    assert win.canvas.page_count() == 2

    win.canvas.place_preset("bottom_right")
    box_br = win.canvas.get_signature_box()
    win.canvas.place_preset("middle_center")
    box_mc = win.canvas.get_signature_box()
    assert box_mc.y0 > box_br.y0
    win.close()


def test_sidebar_no_horizontal_overflow_with_long_cert_at_small_resolution(monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    app = QApplication.instance() or QApplication([])
    win = MainWindow(test_mode=True)
    win.resize(900, 600)
    win.cmb_cert.clear()
    win.cmb_cert.addItem(
        "EMPRESA EXEMPLO DE TECNOLOGIA E SOLUCOES AVANCADAS LTDA:00000000000000 (válido até 30/11/2028)",
        "0102",
    )
    win.show()
    app.processEvents()

    assert win._scroll_area.widget().minimumSizeHint().width() <= win._scroll_area.viewport().width() + 2
    assert win.btn_refresh_certs.geometry().right() <= win._right_panel.width()
    assert win.btn_sign.isVisible()
    assert win.btn_sign.geometry().right() <= win._right_panel.width()
    win.close()
