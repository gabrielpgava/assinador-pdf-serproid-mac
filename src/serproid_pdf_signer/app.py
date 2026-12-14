from __future__ import annotations

import subprocess
import sys
from pathlib import Path

from PySide6.QtCore import QSettings, QThread, QTimer, QUrl, Qt, Signal
from PySide6.QtGui import (
    QAction,
    QDesktopServices,
    QDragEnterEvent,
    QDropEvent,
    QIcon,
    QKeySequence,
    QPixmap,
)
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QDoubleSpinBox,
    QFileDialog,
    QFrame,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSpinBox,
    QSplitter,
    QStatusBar,
    QVBoxLayout,
    QWidget,
)

from serproid_pdf_signer import __version__
from serproid_pdf_signer.canvas import PdfPreviewCanvas
from serproid_pdf_signer.metadata import (
    APP_NAME,
    APP_TAGLINE,
    COPYRIGHT_TEXT,
    DEVELOPER_NAME,
    DEVELOPER_URL,
    LICENSE_NAME,
    LICENSE_URL,
    REPO_URL,
    asset_path,
)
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
    sign_pdf_with_signer,
)
from serproid_pdf_signer.test_mode import TestModeContext, prepare_test_mode

_APP_STYLESHEET = """
QGroupBox {
    font-weight: 600;
    border: 1px solid rgba(128, 136, 154, 0.28);
    border-radius: 8px;
    margin-top: 10px;
    padding: 12px 10px 10px 10px;
}
QGroupBox::title {
    subcontrol-origin: margin;
    left: 10px;
    padding: 0 5px;
}
QPushButton {
    border-radius: 6px;
    padding: 5px 10px;
    border: 1px solid rgba(128, 136, 154, 0.35);
}
QPushButton:hover {
    border-color: rgba(37, 99, 235, 0.7);
}
QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox {
    border-radius: 5px;
    padding: 4px 6px;
    border: 1px solid rgba(128, 136, 154, 0.35);
}
"""


class AboutDialog(QDialog):
    """Janela Sobre exibindo o aplicativo, desenvolvedor (Ideal Opposite) e licença."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle(f"Sobre o {APP_NAME}")
        self.setFixedWidth(440)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 22, 24, 20)
        layout.setSpacing(10)

        icon_lbl = QLabel()
        icon_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        icon_file = asset_path("icon.png")
        if icon_file.is_file():
            pix = QPixmap(str(icon_file)).scaled(
                76,
                76,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
            icon_lbl.setPixmap(pix)
        layout.addWidget(icon_lbl)

        title_lbl = QLabel(f"<b>{APP_NAME}</b>")
        title_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        title_lbl.setStyleSheet("font-size: 18px;")
        layout.addWidget(title_lbl)

        ver_lbl = QLabel(f"Versão {__version__} • macOS")
        ver_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        ver_lbl.setStyleSheet("color: #64748b;")
        layout.addWidget(ver_lbl)

        desc_lbl = QLabel(APP_TAGLINE)
        desc_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        desc_lbl.setWordWrap(True)
        layout.addWidget(desc_lbl)

        sep = QFrame()
        sep.setFrameShape(QFrame.Shape.HLine)
        sep.setFrameShadow(QFrame.Shadow.Sunken)
        layout.addWidget(sep)

        dev_lbl = QLabel(
            f"Desenvolvido por <b>{DEVELOPER_NAME}</b><br>"
            f'<a href="{DEVELOPER_URL}">{DEVELOPER_URL}</a>'
        )
        dev_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        dev_lbl.setOpenExternalLinks(True)
        dev_lbl.setTextInteractionFlags(Qt.TextInteractionFlag.TextBrowserInteraction)
        layout.addWidget(dev_lbl)

        repo_lbl = QLabel(
            f'Código-fonte: <a href="{REPO_URL}">github.com/gabrielpgava/serproid-pdf-signer-mac</a><br>'
            f'Licença: <a href="{LICENSE_URL}">{LICENSE_NAME}</a><br>'
            f'<span style="color:#64748b; font-size:11px;">{COPYRIGHT_TEXT}</span>'
        )
        repo_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        repo_lbl.setOpenExternalLinks(True)
        repo_lbl.setTextInteractionFlags(Qt.TextInteractionFlag.TextBrowserInteraction)
        repo_lbl.setWordWrap(True)
        layout.addWidget(repo_lbl)

        btn_row = QHBoxLayout()
        btn_site = QPushButton(f"Visitar {DEVELOPER_NAME}")
        btn_site.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(DEVELOPER_URL)))
        btn_close = QPushButton("Fechar")
        btn_close.setDefault(True)
        btn_close.clicked.connect(self.accept)
        btn_row.addStretch(1)
        btn_row.addWidget(btn_site)
        btn_row.addWidget(btn_close)
        layout.addLayout(btn_row)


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


class TestSignWorker(QThread):
    """Executa assinatura local efêmera no Modo de Teste sem acionar o SerproID."""

    statusMessage = Signal(str)
    succeeded = Signal(object)
    failed = Signal(str)

    def __init__(
        self,
        input_path: Path,
        output_path: Path,
        config: SignatureConfig,
        test_ctx: TestModeContext,
    ) -> None:
        super().__init__()
        self._input_path = input_path
        self._output_path = output_path
        self._config = config
        self._test_ctx = test_ctx

    def run(self) -> None:
        try:
            self.statusMessage.emit("Assinando com certificado efêmero do Modo de Teste...")
            signer = self._test_ctx.load_signer()
            result = sign_pdf_with_signer(
                input_path=self._input_path,
                output_path=self._output_path,
                pdf_signer_obj=signer,
                config=self._config,
                signer_cn=self._test_ctx.signer_cn,
                chain_files=[self._test_ctx.cert_pem],
            )
            self.succeeded.emit(result)
        except Exception as exc:
            self.failed.emit(str(exc))


class MainWindow(QMainWindow):
    """Janela principal do SerproID PDF Signer para macOS."""

    PIN_TIMEOUT_SECONDS = 40

    def __init__(
        self,
        initial_pdf: str | Path | None = None,
        *,
        test_mode: bool = False,
    ) -> None:
        super().__init__()
        self._test_mode = test_mode
        self._test_ctx: TestModeContext | None = prepare_test_mode() if test_mode else None

        self.setWindowTitle(
            f"{APP_NAME} [Modo de Teste]" if self._test_mode else APP_NAME
        )
        icon_file = asset_path("icon.png")
        if icon_file.is_file():
            self.setWindowIcon(QIcon(str(icon_file)))

        self.resize(1120, 720)
        self.setMinimumSize(860, 580)
        self.setAcceptDrops(True)
        self.setStyleSheet(_APP_STYLESHEET)

        self._settings = QSettings("idealopposite.com", APP_NAME)
        self._current_pdf: Path | None = None
        self._certs: list[SerproCertificate] = []
        self._syncing_controls = False
        self._worker: QThread | None = None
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
        elif self._test_ctx is not None:
            self.open_pdf(self._test_ctx.sample_pdf)

    def _build_menu(self) -> None:
        menubar = self.menuBar()

        file_menu = menubar.addMenu("Arquivo")
        act_open = QAction("Abrir PDF...", self)
        act_open.setShortcut(QKeySequence.StandardKey.Open)
        act_open.triggered.connect(self._choose_pdf)
        file_menu.addAction(act_open)

        act_sign = QAction(f"Assinar PDF com {APP_NAME}...", self)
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

        help_menu = menubar.addMenu("Ajuda")
        act_about_app_menu = QAction(f"Sobre o {APP_NAME}", self)
        act_about_app_menu.setMenuRole(QAction.MenuRole.AboutRole)
        act_about_app_menu.triggered.connect(self._show_about)
        help_menu.addAction(act_about_app_menu)

        act_about_help = QAction(f"Sobre o {APP_NAME}...", self)
        act_about_help.setMenuRole(QAction.MenuRole.NoRole)
        act_about_help.triggered.connect(self._show_about)
        help_menu.addAction(act_about_help)

        act_site = QAction(f"Site da {DEVELOPER_NAME} ({DEVELOPER_URL})", self)
        act_site.triggered.connect(lambda: QDesktopServices.openUrl(QUrl(DEVELOPER_URL)))
        help_menu.addAction(act_site)

        act_repo = QAction("Repositório no GitHub", self)
        act_repo.triggered.connect(lambda: QDesktopServices.openUrl(QUrl(REPO_URL)))
        help_menu.addAction(act_repo)

    def _build_ui(self) -> None:
        splitter = QSplitter(Qt.Orientation.Horizontal, self)
        self.setCentralWidget(splitter)

        # Painel esquerdo: banner de modo de teste (opcional) + barra + canvas + barra PIN
        left_container = QWidget()
        left_container.setMinimumWidth(460)
        left_layout = QVBoxLayout(left_container)
        left_layout.setContentsMargins(10, 8, 10, 8)
        left_layout.setSpacing(6)

        if self._test_mode:
            test_banner = QLabel(
                "MODO DE TESTE ATIVO — usando PDF de exemplo e certificado local efêmero "
                "(sem validade jurídica / não envia solicitação ao SerproID)."
            )
            test_banner.setWordWrap(True)
            test_banner.setStyleSheet(
                "background-color: #FEF3C7; color: #92400E; border: 1px solid #F59E0B; "
                "border-radius: 6px; padding: 7px 10px; font-weight: 600;"
            )
            left_layout.addWidget(test_banner)

        toolbar = QHBoxLayout()
        toolbar.setSpacing(5)
        self.btn_open = QPushButton("Abrir PDF")
        self.btn_open.clicked.connect(self._choose_pdf)
        toolbar.addWidget(self.btn_open)

        toolbar.addSpacing(4)
        self.btn_prev = QPushButton("◀")
        self.btn_prev.setToolTip("Página anterior")
        self.btn_prev.setFixedWidth(30)
        self.btn_prev.clicked.connect(self._prev_page)
        self.lbl_page = QLabel("—")
        self.lbl_page.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_page.setMinimumWidth(44)
        self.lbl_page.setStyleSheet("padding: 0 4px; font-weight: 500;")
        self.btn_next = QPushButton("▶")
        self.btn_next.setToolTip("Próxima página")
        self.btn_next.setFixedWidth(30)
        self.btn_next.clicked.connect(self._next_page)
        self.btn_last = QPushButton("Última")
        self.btn_last.clicked.connect(self._last_page)
        for w in (self.btn_prev, self.lbl_page, self.btn_next, self.btn_last):
            toolbar.addWidget(w)

        toolbar.addStretch(1)
        self.btn_zoom_out = QPushButton("−")
        self.btn_zoom_out.setToolTip("Diminuir zoom")
        self.btn_zoom_out.setFixedWidth(28)
        self.btn_zoom_out.clicked.connect(lambda: self.canvas.zoom_out())
        self.btn_fit = QPushButton("Ajustar")
        self.btn_fit.clicked.connect(lambda: self.canvas.fit_to_view())
        self.btn_zoom_in = QPushButton("+")
        self.btn_zoom_in.setToolTip("Aumentar zoom")
        self.btn_zoom_in.setFixedWidth(28)
        self.btn_zoom_in.clicked.connect(lambda: self.canvas.zoom_in())
        self.btn_center = QPushButton("Centralizar")
        self.btn_center.clicked.connect(self._center_box)
        for w in (self.btn_zoom_out, self.btn_fit, self.btn_zoom_in, self.btn_center):
            toolbar.addWidget(w)

        left_layout.addLayout(toolbar)

        self.canvas = PdfPreviewCanvas()
        self.canvas.boxChanged.connect(self._on_canvas_box_changed)
        self.canvas.pageChanged.connect(self._on_canvas_page_changed)
        self.canvas.zoomChanged.connect(self._on_canvas_zoom_changed)
        left_layout.addWidget(self.canvas, stretch=1)

        self.pin_banner = QFrame()
        self.pin_banner.setVisible(False)
        self.pin_banner.setStyleSheet(
            "QFrame { background-color: rgba(37, 99, 235, 0.12); "
            "border: 1px solid rgba(37, 99, 235, 0.4); border-radius: 6px; }"
        )
        banner_layout = QHBoxLayout(self.pin_banner)
        banner_layout.setContentsMargins(10, 6, 10, 6)
        self.lbl_pin_status = QLabel("Aguardando aprovação do PIN no app SerproID...")
        self.pin_progress = QProgressBar()
        self.pin_progress.setRange(0, self.PIN_TIMEOUT_SECONDS)
        self.pin_progress.setFixedWidth(180)
        banner_layout.addWidget(self.lbl_pin_status, stretch=1)
        banner_layout.addWidget(self.pin_progress)
        left_layout.addWidget(self.pin_banner)

        splitter.addWidget(left_container)

        # Painel direito: área rolável de configurações + ação principal e rodapé fixos
        right_panel = QWidget()
        right_panel.setMinimumWidth(340)
        right_panel.setMaximumWidth(420)
        right_layout = QVBoxLayout(right_panel)
        right_layout.setContentsMargins(8, 8, 8, 8)
        right_layout.setSpacing(8)
        self._right_panel = right_panel

        sidebar = QWidget()
        side_layout = QVBoxLayout(sidebar)
        side_layout.setContentsMargins(0, 0, 4, 0)
        side_layout.setSpacing(8)

        # 1. Certificado
        grp_cert = QGroupBox("1. Certificado Digital")
        cert_layout = QVBoxLayout(grp_cert)
        cert_layout.setSpacing(6)
        cert_row = QHBoxLayout()
        cert_row.setSpacing(6)
        self.cmb_cert = QComboBox()
        self.cmb_cert.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
        )
        self.cmb_cert.setMinimumContentsLength(14)
        self.cmb_cert.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.cmb_cert.currentIndexChanged.connect(self._update_preview_style)
        self.btn_refresh_certs = QPushButton("Atualizar")
        self.btn_refresh_certs.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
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
        pos_vbox = QVBoxLayout(grp_pos)
        pos_vbox.setSpacing(6)

        self.chk_visible = QCheckBox("Assinatura visível no documento")
        self.chk_visible.setChecked(True)
        self.chk_visible.toggled.connect(self._on_visibility_toggled)
        pos_vbox.addWidget(self.chk_visible)

        pos_grid = QGridLayout()
        pos_grid.setHorizontalSpacing(8)
        pos_grid.setVerticalSpacing(6)
        pos_grid.setColumnStretch(1, 1)
        pos_grid.setColumnStretch(3, 1)

        self.spin_page = QSpinBox()
        self.spin_page.setMinimum(1)
        self.spin_page.setMaximum(1)
        self.spin_page.setMinimumWidth(68)
        self.spin_page.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.spin_page.valueChanged.connect(self._on_spin_page_changed)

        self.spin_x = self._make_pt_spinbox(0.0, 4000.0, 137.0)
        self.spin_y = self._make_pt_spinbox(0.0, 4000.0, 90.0)
        self.spin_w = self._make_pt_spinbox(120.0, 2000.0, 320.0)
        self.spin_h = self._make_pt_spinbox(40.0, 1000.0, 66.0)
        for sp in (self.spin_x, self.spin_y, self.spin_w, self.spin_h):
            sp.setMinimumWidth(68)
            sp.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            sp.valueChanged.connect(self._on_coord_spin_changed)

        pos_grid.addWidget(QLabel("Página:"), 0, 0)
        pos_grid.addWidget(self.spin_page, 0, 1)
        pos_grid.addWidget(QLabel("X (pt):"), 1, 0)
        pos_grid.addWidget(self.spin_x, 1, 1)
        pos_grid.addWidget(QLabel("Y (pt):"), 1, 2)
        pos_grid.addWidget(self.spin_y, 1, 3)
        pos_grid.addWidget(QLabel("Largura:"), 2, 0)
        pos_grid.addWidget(self.spin_w, 2, 1)
        pos_grid.addWidget(QLabel("Altura:"), 2, 2)
        pos_grid.addWidget(self.spin_h, 2, 3)
        pos_vbox.addLayout(pos_grid)

        presets_row = QHBoxLayout()
        presets_row.setSpacing(6)
        self.btn_preset_bc = QPushButton("Inf. Centro")
        self.btn_preset_bc.clicked.connect(lambda: self.canvas.place_preset("bottom_center"))
        self.btn_preset_br = QPushButton("Inf. Direita")
        self.btn_preset_br.clicked.connect(lambda: self.canvas.place_preset("bottom_right"))
        self.btn_preset_mc = QPushButton("Centro")
        self.btn_preset_mc.clicked.connect(lambda: self.canvas.place_preset("middle_center"))
        for btn in (self.btn_preset_bc, self.btn_preset_br, self.btn_preset_mc):
            btn.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            presets_row.addWidget(btn)
        pos_vbox.addLayout(presets_row)

        lbl_hint = QLabel("Arraste ou redimensione pelos 4 cantos no PDF.")
        lbl_hint.setWordWrap(True)
        lbl_hint.setStyleSheet("color: #64748b; font-size: 11px;")
        pos_vbox.addWidget(lbl_hint)
        side_layout.addWidget(grp_pos)

        # 3. Aparência e Metadados
        grp_style = QGroupBox("3. Aparência e Metadados")
        style_grid = QGridLayout(grp_style)
        style_grid.setHorizontalSpacing(8)
        style_grid.setVerticalSpacing(6)
        style_grid.setColumnStretch(1, 1)

        logo_field_row = QHBoxLayout()
        logo_field_row.setSpacing(6)
        self.lbl_logo_thumb = QLabel()
        self.lbl_logo_thumb.setFixedSize(26, 26)
        self.lbl_logo_thumb.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_logo_thumb.setStyleSheet(
            "border: 1px solid rgba(128,136,154,0.35); border-radius: 4px;"
        )
        self.edt_logo = QLineEdit()
        self.edt_logo.setPlaceholderText("Opcional (PNG/JPG)")
        self.edt_logo.setReadOnly(True)
        self.edt_logo.setMinimumWidth(60)
        self.edt_logo.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        logo_field_row.addWidget(self.lbl_logo_thumb)
        logo_field_row.addWidget(self.edt_logo, stretch=1)

        logo_btns_row = QHBoxLayout()
        logo_btns_row.setSpacing(6)
        btn_logo = QPushButton("Escolher logo...")
        btn_logo.clicked.connect(self._choose_logo)
        btn_clear_logo = QPushButton("Limpar")
        btn_clear_logo.clicked.connect(self._clear_logo)
        logo_btns_row.addWidget(btn_logo, stretch=1)
        logo_btns_row.addWidget(btn_clear_logo)

        style_grid.addWidget(QLabel("Logo:"), 0, 0)
        style_grid.addLayout(logo_field_row, 0, 1)
        style_grid.addLayout(logo_btns_row, 1, 1)

        self.edt_extra = QLineEdit("Certificado ICP-Brasil (SerproID)")
        self.edt_extra.setMinimumWidth(80)
        self.edt_extra.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.edt_extra.textChanged.connect(self._update_preview_style)
        style_grid.addWidget(QLabel("Linha extra:"), 2, 0)
        style_grid.addWidget(self.edt_extra, 2, 1)

        self.edt_reason = QLineEdit("Assinatura digital ICP-Brasil (SerproID)")
        self.edt_reason.setMinimumWidth(80)
        self.edt_reason.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        style_grid.addWidget(QLabel("Motivo:"), 3, 0)
        style_grid.addWidget(self.edt_reason, 3, 1)

        self.edt_location = QLineEdit()
        self.edt_location.setPlaceholderText("Ex.: Cidade - UF")
        self.edt_location.setMinimumWidth(80)
        self.edt_location.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        style_grid.addWidget(QLabel("Local:"), 4, 0)
        style_grid.addWidget(self.edt_location, 4, 1)

        self.chk_border = QCheckBox("Exibir borda ao redor do carimbo")
        self.chk_border.setChecked(True)
        self.chk_border.toggled.connect(self._update_preview_style)
        style_grid.addWidget(self.chk_border, 5, 0, 1, 2)
        side_layout.addWidget(grp_style)
        side_layout.addStretch(1)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setWidget(sidebar)
        self._scroll_area = scroll
        right_layout.addWidget(scroll, stretch=1)

        # Rodapé fixo fora do scroll (sempre visível mesmo em telas menores)
        divider = QFrame()
        divider.setFrameShape(QFrame.Shape.HLine)
        divider.setFrameShadow(QFrame.Shadow.Sunken)
        right_layout.addWidget(divider)

        sign_label = (
            "Assinar PDF (Modo de Teste)" if self._test_mode else "Assinar PDF com SerproID"
        )
        self.btn_sign = QPushButton(sign_label)
        self.btn_sign.setMinimumHeight(40)
        self.btn_sign.setStyleSheet(
            "QPushButton { background-color: #2563eb; color: white; font-weight: bold; "
            "font-size: 13px; border: none; border-radius: 8px; padding: 8px 12px; }"
            "QPushButton:hover { background-color: #1d4ed8; }"
            "QPushButton:disabled { background-color: #94a3b8; }"
        )
        self.btn_sign.clicked.connect(self._start_signing)
        right_layout.addWidget(self.btn_sign)

        footer_row = QHBoxLayout()
        lbl_dev = QLabel(
            f'<span style="color:#64748b; font-size:11px;">{DEVELOPER_NAME} • '
            f'<a href="{DEVELOPER_URL}">idealopposite.com</a></span>'
        )
        lbl_dev.setOpenExternalLinks(True)
        btn_about = QPushButton("Sobre")
        btn_about.clicked.connect(self._show_about)
        footer_row.addWidget(lbl_dev, stretch=1)
        footer_row.addWidget(btn_about)
        right_layout.addLayout(footer_row)

        splitter.addWidget(right_panel)
        splitter.setCollapsible(0, False)
        splitter.setCollapsible(1, False)
        splitter.setStretchFactor(0, 1)
        splitter.setStretchFactor(1, 0)
        splitter.setSizes([740, 360])

        # Barra de status
        status = QStatusBar(self)
        self.setStatusBar(status)
        self.lbl_status_file = QLabel("Pronto • Arraste ou abra um PDF")
        self.lbl_status_file.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.lbl_status_file.setMinimumWidth(80)
        self.lbl_status_dims = QLabel("")
        self.lbl_status_zoom = QLabel("Zoom: —")
        status.addWidget(self.lbl_status_file, 1)
        status.addPermanentWidget(self.lbl_status_dims)
        status.addPermanentWidget(self.lbl_status_zoom)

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
        self._refresh_logo_thumb()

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

    def _show_about(self) -> None:
        AboutDialog(self).exec()

    def refresh_certificates(self) -> None:
        self.cmb_cert.clear()
        self._certs = []

        if self._test_mode and self._test_ctx is not None:
            self.cmb_cert.addItem("Certificado de Teste Local (RSA-2048 efêmero)", "test")
            self.lbl_cert_status.setText("Modo de Teste ativo — assinatura local sem SerproID.")
            self.lbl_cert_status.setStyleSheet("color: #b45309; font-weight: 500;")
            self._update_preview_style()
            return

        lib = find_pkcs11_library()
        if lib is None:
            self.lbl_cert_status.setText(
                "SerproID Desktop não encontrado em /Applications. "
                "Instale o SerproID Desktop para listar seu certificado."
            )
            self.lbl_cert_status.setStyleSheet("color: #b91c1c;")
            self._update_preview_style()
            return

        try:
            certs = list_certificates(lib)
            self._certs = [c for c in certs if c.has_private_key] or certs
            for cert in self._certs:
                self.cmb_cert.addItem(cert.display_label, cert.cert_id_hex)
            if self._certs:
                self.lbl_cert_status.setText(
                    f"Conectado a {lib.name} • {len(self._certs)} certificado(s) pronto(s)"
                )
                self.lbl_cert_status.setStyleSheet("color: #15803d; font-weight: 500;")
            else:
                self.lbl_cert_status.setText(
                    f"Módulo {lib.name} detectado, mas nenhum certificado ativo foi listado."
                )
                self.lbl_cert_status.setStyleSheet("color: #b45309;")
        except SerproIDError as exc:
            self.lbl_cert_status.setText(str(exc))
            self.lbl_cert_status.setStyleSheet("color: #b91c1c;")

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
        prefix = f"{APP_NAME} [Modo de Teste]" if self._test_mode else APP_NAME
        self.setWindowTitle(f"{prefix} — {resolved.name}")
        self.lbl_status_file.setText(str(resolved))

        pw, ph = self.canvas.page_size_pt()
        w = min(self.spin_w.value(), pw - 20.0)
        h = min(self.spin_h.value(), ph - 20.0)
        x0 = max(0.0, (pw - w) / 2.0)
        y0 = 90.0 if ph > 200.0 else max(10.0, (ph - h) / 2.0)
        self.canvas.set_signature_box(
            SignatureBox(page=self.canvas.current_page(), x0=x0, y0=y0, x1=x0 + w, y1=y0 + h),
            notify=True,
        )
        self._update_page_dims_status()
        self._update_preview_style()

    def _update_page_dims_status(self) -> None:
        pw, ph = self.canvas.page_size_pt()
        mm_w = pw * 25.4 / 72.0
        mm_h = ph * 25.4 / 72.0
        self.lbl_status_dims.setText(f"Página: {pw:.0f}×{ph:.0f} pt ({mm_w:.0f}×{mm_h:.0f} mm)")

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
            self.lbl_page.setText(f"{current_idx + 1} / {total}")
            self._update_page_dims_status()
        finally:
            self._syncing_controls = False

    def _on_canvas_zoom_changed(self, zoom_pct: int) -> None:
        self.lbl_status_zoom.setText(f"Zoom: {zoom_pct}%")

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
        for w in (
            self.spin_page,
            self.spin_x,
            self.spin_y,
            self.spin_w,
            self.spin_h,
            self.btn_center,
            self.btn_preset_bc,
            self.btn_preset_br,
            self.btn_preset_mc,
        ):
            w.setEnabled(checked)

    def _refresh_logo_thumb(self) -> None:
        p = Path(self.edt_logo.text()).expanduser() if self.edt_logo.text() else None
        if p and p.is_file():
            pix = QPixmap(str(p)).scaled(
                24,
                24,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
            self.lbl_logo_thumb.setPixmap(pix)
        else:
            self.lbl_logo_thumb.clear()
            self.lbl_logo_thumb.setText("—")

    def _choose_logo(self) -> None:
        start_dir = (
            str(Path(self.edt_logo.text()).parent) if self.edt_logo.text() else str(Path.home())
        )
        file_path, _ = QFileDialog.getOpenFileName(
            self,
            "Selecionar Logo para o Carimbo",
            start_dir,
            "Imagens (*.png *.jpg *.jpeg *.webp)",
        )
        if file_path:
            self.edt_logo.setText(file_path)
            self._refresh_logo_thumb()
            self._update_preview_style()

    def _clear_logo(self) -> None:
        self.edt_logo.clear()
        self._refresh_logo_thumb()
        self._update_preview_style()

    def _update_preview_style(self) -> None:
        self.cmb_cert.setToolTip(self.cmb_cert.currentText())
        if self._test_mode and self._test_ctx is not None:
            cn = self._test_ctx.signer_cn
        else:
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
        if not self._test_mode and find_pkcs11_library() is None:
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
            embed_chain=not self._test_mode,
        )

        self.btn_sign.setEnabled(False)

        if self._test_mode and self._test_ctx is not None:
            self.lbl_pin_status.setText("Executando assinatura em Modo de Teste...")
            self.pin_progress.setRange(0, 0)
            self.pin_banner.setVisible(True)
            worker = TestSignWorker(self._current_pdf, out_path, cfg, self._test_ctx)
        else:
            self._remaining_seconds = self.PIN_TIMEOUT_SECONDS
            self.pin_progress.setRange(0, self.PIN_TIMEOUT_SECONDS)
            self.pin_progress.setValue(self._remaining_seconds)
            self.lbl_pin_status.setText("Conectando ao SerproID...")
            self.pin_banner.setVisible(True)
            self._countdown_timer.start()
            worker = SignWorker(self._current_pdf, out_path, cfg)

        self._worker = worker
        worker.statusMessage.connect(self.lbl_pin_status.setText)
        worker.succeeded.connect(self._on_sign_succeeded)
        worker.failed.connect(self._on_sign_failed)
        worker.start()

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
            trust_label = "CA de teste confiável" if self._test_mode else "ICP-Brasil confiável"
            status_lines.append(
                f"Validação offline: íntegra={'sim' if val.intact else 'não'}, "
                f"válida={'sim' if val.valid else 'não'}, "
                f"{trust_label}={'sim' if val.trusted else 'não'}"
            )

        msg = QMessageBox(self)
        msg.setIcon(QMessageBox.Icon.Information)
        msg.setWindowTitle(f"{APP_NAME} — PDF assinado")
        msg.setText(
            "Documento assinado em Modo de Teste (sem validade jurídica)."
            if self._test_mode
            else f"Documento assinado digitalmente com {APP_NAME} (PAdES-B / ICP-Brasil)."
        )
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
        QMessageBox.critical(self, f"{APP_NAME} — Falha na assinatura", error_msg)


def run_gui(initial_pdf: str | None = None, *, test_mode: bool = False) -> int:
    """Inicia a interface gráfica macOS."""
    app = QApplication.instance() or QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setApplicationDisplayName(APP_NAME)
    app.setOrganizationName(DEVELOPER_NAME)
    app.setOrganizationDomain("idealopposite.com")
    icon_file = asset_path("icon.png")
    if icon_file.is_file():
        app.setWindowIcon(QIcon(str(icon_file)))

    win = MainWindow(initial_pdf=initial_pdf, test_mode=test_mode)
    win.show()
    return app.exec()
