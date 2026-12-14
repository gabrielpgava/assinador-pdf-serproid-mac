from __future__ import annotations

import subprocess
import sys
from pathlib import Path

from PySide6.QtCore import QSettings, QThread, QTimer, Qt, Signal
from PySide6.QtGui import QAction, QDragEnterEvent, QDropEvent, QKeySequence
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from serproid_pdf_signer.canvas import PdfPreviewCanvas
from serproid_pdf_signer.serproid import (
    SerproCertificate,
    SerproIDError,
    find_pkcs11_library,
    list_certificates,
)
from serproid_pdf_signer.signer import (
    SignResult,
    SignatureBox,
    SignatureConfig,
    sign_pdf_with_serproid,
)


class SignWorker(QThread):
    """Executa a assinatura PKCS#11 fora da thread principal da interface macOS."""

    statusMessage = Signal(str)
    succeeded = Signal(object)
    failed = Signal(str)

    def __init__(self, input_path: Path, output_path: Path, config: SignatureConfig) -> None:
        super().__init__()
        self._input_path = input_path
        self._output_path = output_path
        self._config = config

    def run(self) -> None:
        try:
            result = sign_pdf_with_serproid(
                input_path=self._input_path,
                output_path=self._output_path,
                config=self._config,
                progress_callback=self.statusMessage.emit,
            )
            self.succeeded.emit(result)
        except Exception as exc:
            self.failed.emit(str(exc))


class MainWindow(QMainWindow):
    """Janela principal focada em macOS para posicionar e assinar PDFs com SerproID."""

    PIN_TIMEOUT_SECONDS = 40

    def __init__(self, initial_pdf: str | Path | None = None) -> None:
        super().__init__()
        self.setWindowTitle("SerproID PDF Signer (macOS)")
        self.resize(1220, 820)
        self.setAcceptDrops(True)

        self._settings = QSettings("serproid-pdf-signer-mac", "SerproIDPDFSigner")
        self._current_pdf: Path | None = None
        self._certs: list[SerproCertificate] = []
        self._syncing_controls = False
        self._worker: SignWorker | None = None
        self._remaining_seconds = 0

        self._countdown_timer = QTimer(self)
        self._countdown_timer.setInterval(1000)
        self._countdown_timer.timeout.connect(self._on_countdown_tick)

        self._build_menu()
        self._build_ui()
        self._load_preferences()
        self.refresh_certificates()

        if initial_pdf:
            self.open_pdf(Path(initial_pdf))

    def _build_menu(self) -> None:
        menubar = self.menuBar()

        file_menu = menubar.addMenu("Arquivo")
        act_open = QAction("Abrir PDF...", self)
        act_open.setShortcut(QKeySequence.StandardKey.Open)
        act_open.triggered.connect(self._choose_pdf)
        file_menu.addAction(act_open)

        act_sign = QAction("Assinar PDF com SerproID...", self)
        act_sign.setShortcut(QKeySequence("Ctrl+Shift+S"))
        act_sign.triggered.connect(self._start_signing)
        file_menu.addAction(act_sign)

        file_menu.addSeparator()
        act_quit = QAction("Sair", self)
        act_quit.setShortcut(QKeySequence.StandardKey.Quit)
        act_quit.triggered.connect(self.close)
        file_menu.addAction(act_quit)

        view_menu = menubar.addMenu("Exibir")
        act_zoom_in = QAction("Aumentar Zoom", self)
        act_zoom_in.setShortcut(QKeySequence.StandardKey.ZoomIn)
        act_zoom_in.triggered.connect(lambda: self.canvas.zoom_in())
        view_menu.addAction(act_zoom_in)

        act_zoom_out = QAction("Diminuir Zoom", self)
        act_zoom_out.setShortcut(QKeySequence.StandardKey.ZoomOut)
        act_zoom_out.triggered.connect(lambda: self.canvas.zoom_out())
        view_menu.addAction(act_zoom_out)

        act_fit = QAction("Ajustar à Janela", self)
        act_fit.setShortcut(QKeySequence("Ctrl+0"))
        act_fit.triggered.connect(lambda: self.canvas.fit_to_view())
        view_menu.addAction(act_fit)

    def _build_ui(self) -> None:
        splitter = QSplitter(Qt.Orientation.Horizontal, self)
        self.setCentralWidget(splitter)

        # Painel esquerdo: barra superior + canvas + barra de progresso PIN
        left_container = QWidget()
        left_layout = QVBoxLayout(left_container)
        left_layout.setContentsMargins(8, 8, 8, 8)
        left_layout.setSpacing(6)

        toolbar = QHBoxLayout()
        self.btn_open = QPushButton("Abrir PDF...")
        self.btn_open.clicked.connect(self._choose_pdf)
        toolbar.addWidget(self.btn_open)

        toolbar.addSpacing(8)
        self.btn_prev = QPushButton("◀ Anterior")
        self.btn_prev.clicked.connect(self._prev_page)
        self.lbl_page = QLabel("Nenhum PDF carregado")
        self.btn_next = QPushButton("Próxima ▶")
        self.btn_next.clicked.connect(self._next_page)
        self.btn_last = QPushButton("Última")
        self.btn_last.clicked.connect(self._last_page)
        for w in (self.btn_prev, self.lbl_page, self.btn_next, self.btn_last):
            toolbar.addWidget(w)

        toolbar.addStretch(1)
        self.btn_zoom_out = QPushButton("−")
        self.btn_zoom_out.setFixedWidth(30)
        self.btn_zoom_out.clicked.connect(lambda: self.canvas.zoom_out())
        self.btn_fit = QPushButton("Ajustar")
        self.btn_fit.clicked.connect(lambda: self.canvas.fit_to_view())
        self.btn_zoom_in = QPushButton("+")
        self.btn_zoom_in.setFixedWidth(30)
        self.btn_zoom_in.clicked.connect(lambda: self.canvas.zoom_in())
        self.btn_center = QPushButton("Centralizar carimbo")
        self.btn_center.clicked.connect(self._center_box)
        for w in (self.btn_zoom_out, self.btn_fit, self.btn_zoom_in, self.btn_center):
            toolbar.addWidget(w)

        left_layout.addLayout(toolbar)

        self.canvas = PdfPreviewCanvas()
        self.canvas.boxChanged.connect(self._on_canvas_box_changed)
        self.canvas.pageChanged.connect(self._on_canvas_page_changed)
        left_layout.addWidget(self.canvas, stretch=1)

        self.pin_banner = QFrame()
        self.pin_banner.setVisible(False)
        banner_layout = QHBoxLayout(self.pin_banner)
        banner_layout.setContentsMargins(8, 6, 8, 6)
        self.lbl_pin_status = QLabel("Aguardando aprovação do PIN no app SerproID...")
        self.pin_progress = QProgressBar()
        self.pin_progress.setRange(0, self.PIN_TIMEOUT_SECONDS)
        self.pin_progress.setFixedWidth(180)
        banner_layout.addWidget(self.lbl_pin_status, stretch=1)
        banner_layout.addWidget(self.pin_progress)
        left_layout.addWidget(self.pin_banner)

        splitter.addWidget(left_container)

        # Painel direito: configurações
        sidebar = QWidget()
        side_layout = QVBoxLayout(sidebar)
        side_layout.setContentsMargins(10, 10, 10, 10)
        side_layout.setSpacing(10)

        # 1. Certificado SerproID
        grp_cert = QGroupBox("1. Certificado SerproID (macOS PKCS#11)")
        cert_layout = QVBoxLayout(grp_cert)
        cert_row = QHBoxLayout()
        self.cmb_cert = QComboBox()
        self.cmb_cert.currentIndexChanged.connect(self._update_preview_style)
        self.btn_refresh_certs = QPushButton("Atualizar")
        self.btn_refresh_certs.clicked.connect(self.refresh_certificates)
        cert_row.addWidget(self.cmb_cert, stretch=1)
        cert_row.addWidget(self.btn_refresh_certs)
        cert_layout.addLayout(cert_row)
        self.lbl_cert_status = QLabel("Verificando módulo SerproID...")
        self.lbl_cert_status.setWordWrap(True)
        cert_layout.addWidget(self.lbl_cert_status)
        side_layout.addWidget(grp_cert)

        # 2. Posicionamento
        grp_pos = QGroupBox("2. Posicionamento na Página")
        pos_form = QFormLayout(grp_pos)
        self.chk_visible = QCheckBox("Assinatura visível no documento")
        self.chk_visible.setChecked(True)
        self.chk_visible.toggled.connect(self._on_visibility_toggled)
        pos_form.addRow(self.chk_visible)

        self.spin_page = QSpinBox()
        self.spin_page.setMinimum(1)
        self.spin_page.setMaximum(1)
        self.spin_page.valueChanged.connect(self._on_spin_page_changed)
        pos_form.addRow("Página:", self.spin_page)

        self.spin_x = self._make_pt_spinbox(0.0, 4000.0, 137.0)
        self.spin_y = self._make_pt_spinbox(0.0, 4000.0, 90.0)
        self.spin_w = self._make_pt_spinbox(120.0, 2000.0, 320.0)
        self.spin_h = self._make_pt_spinbox(40.0, 1000.0, 66.0)
        for sp in (self.spin_x, self.spin_y, self.spin_w, self.spin_h):
            sp.valueChanged.connect(self._on_coord_spin_changed)

        pos_form.addRow("X (pt):", self.spin_x)
        pos_form.addRow("Y (pt):", self.spin_y)
        pos_form.addRow("Largura (pt):", self.spin_w)
        pos_form.addRow("Altura (pt):", self.spin_h)

        lbl_hint = QLabel("Dica: arraste ou redimensione o quadro diretamente sobre o PDF.")
        lbl_hint.setWordWrap(True)
        pos_form.addRow(lbl_hint)
        side_layout.addWidget(grp_pos)

        # 3. Aparência e Metadados
        grp_style = QGroupBox("3. Aparência e Metadados")
        style_form = QFormLayout(grp_style)

        logo_row = QHBoxLayout()
        self.edt_logo = QLineEdit()
        self.edt_logo.setPlaceholderText("Opcional (PNG/JPG)")
        self.edt_logo.setReadOnly(True)
        btn_logo = QPushButton("Escolher...")
        btn_logo.clicked.connect(self._choose_logo)
        btn_clear_logo = QPushButton("Limpar")
        btn_clear_logo.clicked.connect(self._clear_logo)
        logo_row.addWidget(self.edt_logo, stretch=1)
        logo_row.addWidget(btn_logo)
        logo_row.addWidget(btn_clear_logo)
        style_form.addRow("Logo:", logo_row)

        self.edt_extra = QLineEdit("Certificado ICP-Brasil (SerproID)")
        self.edt_extra.textChanged.connect(self._update_preview_style)
        style_form.addRow("Linha extra:", self.edt_extra)

        self.edt_reason = QLineEdit("Assinatura digital ICP-Brasil (SerproID)")
        style_form.addRow("Motivo:", self.edt_reason)

        self.edt_location = QLineEdit()
        self.edt_location.setPlaceholderText("Ex.: Cidade - UF")
        style_form.addRow("Local:", self.edt_location)

        self.chk_border = QCheckBox("Exibir borda ao redor do carimbo")
        self.chk_border.setChecked(True)
        self.chk_border.toggled.connect(self._update_preview_style)
        style_form.addRow(self.chk_border)
        side_layout.addWidget(grp_style)

        # 4. Assinar
        self.btn_sign = QPushButton("Assinar PDF com SerproID")
        self.btn_sign.setMinimumHeight(42)
        self.btn_sign.setStyleSheet(
            "QPushButton { background-color: #2563eb; color: white; font-weight: bold; "
            "border-radius: 6px; padding: 8px 14px; }"
            "QPushButton:disabled { background-color: #94a3b8; }"
        )
        self.btn_sign.clicked.connect(self._start_signing)
        side_layout.addWidget(self.btn_sign)
        side_layout.addStretch(1)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(sidebar)
        scroll.setMinimumWidth(340)
        scroll.setMaximumWidth(420)
        splitter.addWidget(scroll)
        splitter.setStretchFactor(0, 1)
        splitter.setStretchFactor(1, 0)

    @staticmethod
    def _make_pt_spinbox(min_val: float, max_val: float, default: float) -> QDoubleSpinBox:
        sp = QDoubleSpinBox()
        sp.setDecimals(1)
        sp.setRange(min_val, max_val)
        sp.setSingleStep(2.0)
        sp.setValue(default)
        return sp

    def _load_preferences(self) -> None:
        logo = self._settings.value("logo_path", "", type=str)
        if logo and Path(logo).is_file():
            self.edt_logo.setText(logo)
        self.edt_extra.setText(
            self._settings.value("extra_line", "Certificado ICP-Brasil (SerproID)", type=str)
        )
        self.edt_reason.setText(
            self._settings.value("reason", "Assinatura digital ICP-Brasil (SerproID)", type=str)
        )
        self.edt_location.setText(self._settings.value("location", "", type=str))
        self.chk_border.setChecked(self._settings.value("show_border", True, type=bool))
        self.spin_w.setValue(float(self._settings.value("box_width", 320.0)))
        self.spin_h.setValue(float(self._settings.value("box_height", 66.0)))

    def _save_preferences(self) -> None:
        self._settings.setValue("logo_path", self.edt_logo.text())
        self._settings.setValue("extra_line", self.edt_extra.text())
        self._settings.setValue("reason", self.edt_reason.text())
        self._settings.setValue("location", self.edt_location.text())
        self._settings.setValue("show_border", self.chk_border.isChecked())
        self._settings.setValue("box_width", self.spin_w.value())
        self._settings.setValue("box_height", self.spin_h.value())

    def closeEvent(self, event) -> None:
        self._save_preferences()
        self.canvas.close_document()
        super().closeEvent(event)

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        if event.mimeData().hasUrls():
            for url in event.mimeData().urls():
                if url.isLocalFile() and url.toLocalFile().lower().endswith(".pdf"):
                    event.acceptProposedAction()
                    return
        event.ignore()

    def dropEvent(self, event: QDropEvent) -> None:
        for url in event.mimeData().urls():
            local = url.toLocalFile()
            if local.lower().endswith(".pdf"):
                self.open_pdf(Path(local))
                return

    def refresh_certificates(self) -> None:
        self.cmb_cert.clear()
        self._certs = []
        lib = find_pkcs11_library()
        if lib is None:
            self.lbl_cert_status.setText(
                "SerproID Desktop não encontrado em /Applications. "
                "Instale o SerproID Desktop para listar seu certificado."
            )
            self._update_preview_style()
            return

        try:
            certs = list_certificates(lib)
            self._certs = [c for c in certs if c.has_private_key] or certs
            for cert in self._certs:
                self.cmb_cert.addItem(cert.display_label, cert.cert_id_hex)
            if self._certs:
                self.lbl_cert_status.setText(
                    f"Módulo detectado: {lib.name} ({len(self._certs)} certificado(s))"
                )
            else:
                self.lbl_cert_status.setText(
                    f"Módulo {lib.name} detectado, mas nenhum certificado ativo foi listado."
                )
        except SerproIDError as exc:
            self.lbl_cert_status.setText(str(exc))

        self._update_preview_style()

    def _selected_cert(self) -> SerproCertificate | None:
        idx = self.cmb_cert.currentIndex()
        if 0 <= idx < len(self._certs):
            return self._certs[idx]
        return None

    def _choose_pdf(self) -> None:
        start_dir = str(self._current_pdf.parent) if self._current_pdf else str(Path.home())
        file_path, _ = QFileDialog.getOpenFileName(
            self, "Selecionar PDF para assinar", start_dir, "Arquivos PDF (*.pdf)"
        )
        if file_path:
            self.open_pdf(Path(file_path))

    def open_pdf(self, pdf_path: Path) -> None:
        resolved = pdf_path.expanduser().resolve()
        if not resolved.is_file():
            QMessageBox.warning(self, "Arquivo não encontrado", str(resolved))
            return
        try:
            self.canvas.load_pdf(resolved, initial_page=-1)
        except Exception as exc:
            QMessageBox.critical(self, "Erro ao abrir PDF", str(exc))
            return

        self._current_pdf = resolved
        self.setWindowTitle(f"SerproID PDF Signer — {resolved.name}")
        # Aplica tamanho preferido de caixa mantendo centralização
        pw, ph = self.canvas.page_size_pt()
        w = min(self.spin_w.value(), pw - 20.0)
        h = min(self.spin_h.value(), ph - 20.0)
        x0 = max(0.0, (pw - w) / 2.0)
        y0 = 90.0 if ph > 200.0 else max(10.0, (ph - h) / 2.0)
        self.canvas.set_signature_box(
            SignatureBox(page=self.canvas.current_page(), x0=x0, y0=y0, x1=x0 + w, y1=y0 + h),
            notify=True,
        )
        self._update_preview_style()

    def _prev_page(self) -> None:
        if self.canvas.page_count() > 0:
            self.canvas.set_page(self.canvas.current_page() - 1)

    def _next_page(self) -> None:
        if self.canvas.page_count() > 0:
            self.canvas.set_page(self.canvas.current_page() + 1)

    def _last_page(self) -> None:
        if self.canvas.page_count() > 0:
            self.canvas.set_page(self.canvas.page_count() - 1)

    def _center_box(self) -> None:
        self.canvas.center_signature_box()

    def _on_canvas_page_changed(self, current_idx: int, total: int) -> None:
        self._syncing_controls = True
        try:
            self.spin_page.setMaximum(max(1, total))
            self.spin_page.setValue(current_idx + 1)
            self.lbl_page.setText(f"Página {current_idx + 1} de {total}")
        finally:
            self._syncing_controls = False

    def _on_spin_page_changed(self, value: int) -> None:
        if not self._syncing_controls:
            self.canvas.set_page(value - 1)

    def _on_canvas_box_changed(self, box: SignatureBox) -> None:
        self._syncing_controls = True
        try:
            self.spin_x.setValue(box.x0)
            self.spin_y.setValue(box.y0)
            self.spin_w.setValue(box.width)
            self.spin_h.setValue(box.height)
        finally:
            self._syncing_controls = False

    def _on_coord_spin_changed(self) -> None:
        if self._syncing_controls or self._current_pdf is None:
            return
        x0 = self.spin_x.value()
        y0 = self.spin_y.value()
        w = self.spin_w.value()
        h = self.spin_h.value()
        self.canvas.set_signature_box(
            SignatureBox(page=self.canvas.current_page(), x0=x0, y0=y0, x1=x0 + w, y1=y0 + h),
            notify=False,
        )

    def _on_visibility_toggled(self, checked: bool) -> None:
        self.canvas.set_signature_visible(checked)
        for w in (self.spin_page, self.spin_x, self.spin_y, self.spin_w, self.spin_h, self.btn_center):
            w.setEnabled(checked)

    def _choose_logo(self) -> None:
        start_dir = str(Path(self.edt_logo.text()).parent) if self.edt_logo.text() else str(Path.home())
        file_path, _ = QFileDialog.getOpenFileName(
            self,
            "Selecionar Logo para o Carimbo",
            start_dir,
            "Imagens (*.png *.jpg *.jpeg *.webp)",
        )
        if file_path:
            self.edt_logo.setText(file_path)
            self._update_preview_style()

    def _clear_logo(self) -> None:
        self.edt_logo.clear()
        self._update_preview_style()

    def _update_preview_style(self) -> None:
        cert = self._selected_cert()
        cn = cert.common_name if cert else "Assinante SerproID"
        self.canvas.set_preview_style(
            signer_cn=cn,
            extra_line=self.edt_extra.text(),
            logo_path=self.edt_logo.text() or None,
            show_border=self.chk_border.isChecked(),
        )

    def _start_signing(self) -> None:
        if self._current_pdf is None:
            QMessageBox.information(self, "Selecione um PDF", "Abra um arquivo PDF antes de assinar.")
            return
        if find_pkcs11_library() is None:
            QMessageBox.warning(
                self,
                "SerproID não encontrado",
                "Instale e configure o SerproID Desktop em /Applications antes de assinar.",
            )
            return

        default_out = self._current_pdf.with_name(f"{self._current_pdf.stem}_assinado.pdf")
        out_path_str, _ = QFileDialog.getSaveFileName(
            self,
            "Salvar PDF Assinado",
            str(default_out),
            "Arquivos PDF (*.pdf)",
        )
        if not out_path_str:
            return

        out_path = Path(out_path_str)
        if out_path.resolve() == self._current_pdf.resolve():
            QMessageBox.warning(
                self,
                "Escolha outro nome",
                "Para preservar o original, salve o PDF assinado com outro nome.",
            )
            return

        self._save_preferences()
        cert = self._selected_cert()
        box = self.canvas.get_signature_box() if self.chk_visible.isChecked() else None

        cfg = SignatureConfig(
            cert_id_hex=cert.cert_id_hex if cert else "",
            visible=self.chk_visible.isChecked(),
            box=box,
            logo_path=self.edt_logo.text() or None,
            reason=self.edt_reason.text().strip() or "Assinatura digital ICP-Brasil (SerproID)",
            location=self.edt_location.text().strip(),
            extra_line=self.edt_extra.text().strip(),
            show_border=self.chk_border.isChecked(),
            embed_chain=True,
        )

        self.btn_sign.setEnabled(False)
        self._remaining_seconds = self.PIN_TIMEOUT_SECONDS
        self.pin_progress.setValue(self._remaining_seconds)
        self.lbl_pin_status.setText("Conectando ao SerproID...")
        self.pin_banner.setVisible(True)
        self._countdown_timer.start()

        self._worker = SignWorker(self._current_pdf, out_path, cfg)
        self._worker.statusMessage.connect(self.lbl_pin_status.setText)
        self._worker.succeeded.connect(self._on_sign_succeeded)
        self._worker.failed.connect(self._on_sign_failed)
        self._worker.start()

    def _on_countdown_tick(self) -> None:
        self._remaining_seconds = max(0, self._remaining_seconds - 1)
        self.pin_progress.setValue(self._remaining_seconds)
        if self._remaining_seconds > 0:
            self.lbl_pin_status.setText(
                f"Aguardando aprovação do PIN no aplicativo SerproID no celular... ({self._remaining_seconds}s)"
            )

    def _stop_signing_ui(self) -> None:
        self._countdown_timer.stop()
        self.pin_banner.setVisible(False)
        self.btn_sign.setEnabled(True)

    def _on_sign_succeeded(self, result: SignResult) -> None:
        self._stop_signing_ui()
        val = result.validation
        status_lines = [
            f"Arquivo salvo em:\n{result.output_path}",
            f"Campo: {result.field_name}",
            f"Titular: {result.signer_cn}",
        ]
        if val:
            status_lines.append(
                f"Validação offline: íntegra={'sim' if val.intact else 'não'}, "
                f"válida={'sim' if val.valid else 'não'}, "
                f"ICP-Brasil confiável={'sim' if val.trusted else 'não'}"
            )

        msg = QMessageBox(self)
        msg.setIcon(QMessageBox.Icon.Information)
        msg.setWindowTitle("PDF assinado com sucesso")
        msg.setText("Documento assinado digitalmente com SerproID (PAdES-B / ICP-Brasil).")
        msg.setInformativeText("\n".join(status_lines))
        btn_finder = msg.addButton("Mostrar no Finder", QMessageBox.ButtonRole.ActionRole)
        btn_open = msg.addButton("Abrir PDF", QMessageBox.ButtonRole.ActionRole)
        msg.addButton("Fechar", QMessageBox.ButtonRole.AcceptRole)
        msg.exec()

        clicked = msg.clickedButton()
        if clicked == btn_finder:
            subprocess.run(["open", "-R", str(result.output_path)], check=False)
        elif clicked == btn_open:
            subprocess.run(["open", str(result.output_path)], check=False)

    def _on_sign_failed(self, error_msg: str) -> None:
        self._stop_signing_ui()
        QMessageBox.critical(self, "Falha na assinatura SerproID", error_msg)


def run_gui(initial_pdf: str | None = None) -> int:
    """Inicia a interface gráfica macOS."""
    app = QApplication.instance() or QApplication(sys.argv)
    app.setApplicationName("SerproID PDF Signer")
    app.setOrganizationName("serproid-pdf-signer-mac")
    win = MainWindow(initial_pdf=initial_pdf)
    win.show()
    return app.exec()
