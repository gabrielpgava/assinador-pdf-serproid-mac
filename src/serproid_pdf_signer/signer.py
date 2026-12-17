from __future__ import annotations

import shutil
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from PIL import Image
from pkcs11 import Attribute, ObjectClass
from pkcs11.exceptions import FunctionCancelled, PKCS11Error
from pyhanko.keys import load_certs_from_pemder
from pyhanko.pdf_utils import images, layout, text
from pyhanko.pdf_utils.incremental_writer import IncrementalPdfFileWriter
from pyhanko.pdf_utils.reader import PdfFileReader
from pyhanko.sign import pkcs11 as ph_p11, signers
from pyhanko.sign.fields import SigFieldSpec, SigSeedSubFilter
from pyhanko.sign.validation import validate_pdf_signature
from pyhanko.stamp import TextStampStyle
from pyhanko_certvalidator import ValidationContext

from serproid_pdf_signer.serproid import (
    SerproIDError,
    SerproIDTimeoutError,
    find_icp_brasil_chain_files,
    find_pkcs11_library,
    open_serproid_session,
)


@dataclass(frozen=True)
class SignatureBox:
    """Caixa retangular de assinatura em coordenadas PDF (origem no canto inferior esquerdo, pontos)."""

    page: int
    x0: float
    y0: float
    x1: float
    y1: float

    @property
    def width(self) -> float:
        return self.x1 - self.x0

    @property
    def height(self) -> float:
        return self.y1 - self.y0

    def clamped(
        self,
        page_width: float,
        page_height: float,
        min_width: float = 120.0,
        min_height: float = 40.0,
    ) -> SignatureBox:
        """Garante dimensões mínimas e mantém a caixa dentro dos limites da página."""
        w = max(min_width, min(self.width, page_width))
        h = max(min_height, min(self.height, page_height))
        x0 = max(0.0, min(self.x0, page_width - w))
        y0 = max(0.0, min(self.y0, page_height - h))
        return SignatureBox(
            page=max(0, self.page),
            x0=round(x0, 2),
            y0=round(y0, 2),
            x1=round(x0 + w, 2),
            y1=round(y0 + h, 2),
        )

    @classmethod
    def from_top_left(
        cls,
        page: int,
        page_height: float,
        x: float,
        y: float,
        w: float,
        h: float,
    ) -> SignatureBox:
        """Converte coordenadas com origem no canto superior esquerdo (UI/Qt) para coordenadas PDF."""
        y1 = page_height - y
        y0 = y1 - h
        return cls(page=page, x0=x, y0=y0, x1=x + w, y1=y1)

    def to_top_left(self, page_height: float) -> tuple[float, float, float, float]:
        """Retorna (x, y_top, width, height) com origem no canto superior esquerdo."""
        y_top = page_height - self.y1
        return (self.x0, y_top, self.width, self.height)


@dataclass(frozen=True)
class SignatureConfig:
    """Opções de posicionamento, aparência e metadados da assinatura."""

    cert_id_hex: str = ""
    visible: bool = True
    box: SignatureBox | None = None
    logo_path: str | None = None
    reason: str = "Assinatura digital ICP-Brasil (SerproID)"
    location: str = ""
    signer_display_name: str | None = None
    extra_line: str = "Certificado ICP-Brasil (SerproID)"
    show_border: bool = True
    border_color: tuple[float, float, float] = (0.35, 0.42, 0.58)
    field_name: str | None = None
    embed_chain: bool = True


@dataclass(frozen=True)
class ValidationSummary:
    """Resumo da verificação criptográfica offline de uma assinatura embutida."""

    intact: bool
    valid: bool
    trusted: bool
    bottom_line: bool
    signer_cn: str
    details: str


@dataclass(frozen=True)
class SignResult:
    """Resultado da assinatura de um arquivo PDF."""

    output_path: Path
    field_name: str
    signer_cn: str
    validation: ValidationSummary | None


def _latin1_safe(value: str) -> str:
    return value.encode("latin-1", "replace").decode("latin-1")


def _select_font_size(box_width: float, box_height: float) -> int:
    if box_height < 52 or box_width < 220:
        return 7
    if box_height >= 85 and box_width >= 320:
        return 9
    return 8


def build_stamp_style(
    config: SignatureConfig,
    signer_cn: str,
    box_width: float,
    box_height: float,
) -> TextStampStyle:
    """Cria um TextStampStyle novo para cada PDF, evitando reuso de PdfImage entre writers."""
    display_name = _latin1_safe(config.signer_display_name or signer_cn)
    lines = ["Assinado digitalmente por:", display_name]
    if config.extra_line.strip():
        lines.append(_latin1_safe(config.extra_line.strip()))
    lines.append("Data: %(ts)s")
    stamp_text = "\n".join(lines)

    font_size = _select_font_size(box_width, box_height)
    border_width = 1 if config.show_border else 0

    logo_file = Path(config.logo_path).expanduser() if config.logo_path else None
    if logo_file and logo_file.is_file():
        img = Image.open(logo_file)
        total_w = max(120, int(round(box_width)))
        total_h = max(40, int(round(box_height)))
        pad = 6 if total_h < 56 else 8
        logo_slot = max(24, min(total_h - 2 * pad, int(round(total_w * 0.22))))
        bg_right = max(8, total_w - pad - logo_slot)
        text_left = pad + logo_slot + 8
        if text_left >= total_w - 40:
            text_left = max(32, total_w // 3)
        return TextStampStyle(
            stamp_text=stamp_text,
            timestamp_format="%d/%m/%Y %H:%M:%S %z",
            border_width=border_width,
            border_color=config.border_color,
            background=images.PdfImage(img),
            background_opacity=1.0,
            background_layout=layout.SimpleBoxLayoutRule(
                x_align=layout.AxisAlignment.ALIGN_MIN,
                y_align=layout.AxisAlignment.ALIGN_MID,
                margins=layout.Margins(left=pad, right=bg_right, top=pad, bottom=pad),
                inner_content_scaling=layout.InnerScaling.SHRINK_TO_FIT,
            ),
            inner_content_layout=layout.SimpleBoxLayoutRule(
                x_align=layout.AxisAlignment.ALIGN_MIN,
                y_align=layout.AxisAlignment.ALIGN_MID,
                margins=layout.Margins(left=text_left, right=pad, top=4, bottom=4),
                inner_content_scaling=layout.InnerScaling.SHRINK_TO_FIT,
            ),
            text_box_style=text.TextBoxStyle(font_size=font_size),
        )

    return TextStampStyle(
        stamp_text=stamp_text,
        timestamp_format="%d/%m/%Y %H:%M:%S %z",
        border_width=border_width,
        border_color=config.border_color,
        inner_content_layout=layout.SimpleBoxLayoutRule(
            x_align=layout.AxisAlignment.ALIGN_MIN,
            y_align=layout.AxisAlignment.ALIGN_MID,
            margins=layout.Margins(left=8, right=8, top=6, bottom=6),
            inner_content_scaling=layout.InnerScaling.SHRINK_TO_FIT,
        ),
        text_box_style=text.TextBoxStyle(font_size=font_size),
    )


def _deref(obj):
    return obj.get_object() if hasattr(obj, "get_object") else obj


def iter_page_dimensions(reader: PdfFileReader) -> list[tuple[float, float]]:
    """Percorre a árvore /Pages resolvendo /CropBox e /MediaBox herdados."""
    try:
        pages_root = reader.root.raw_get("/Pages")
    except KeyError as exc:
        raise SerproIDError("Estrutura /Pages ausente no PDF.") from exc

    dimensions: list[tuple[float, float]] = []
    visited: set[tuple[int, int]] = set()

    def _walk(node_ref, inherited_media_box, inherited_crop_box) -> None:
        if hasattr(node_ref, "idnum") and hasattr(node_ref, "generation"):
            key = (int(node_ref.idnum), int(node_ref.generation))
            if key in visited:
                return
            visited.add(key)

        node = _deref(node_ref)
        if not hasattr(node, "get"):
            return

        media_box = _deref(node.get("/MediaBox")) or inherited_media_box
        crop_box = _deref(node.get("/CropBox")) or inherited_crop_box

        kids = _deref(node.get("/Kids"))
        if kids is not None:
            for kid in kids:
                _walk(kid, media_box, crop_box)
            return

        box = crop_box or media_box
        if box is None:
            raise SerproIDError("Página do PDF não possui /MediaBox nem /CropBox.")
        x0, y0, x1, y1 = [float(_deref(v)) for v in box]
        dimensions.append((abs(x1 - x0), abs(y1 - y0)))

    _walk(pages_root, None, None)
    if not dimensions:
        raise SerproIDError("Nenhuma página encontrada no PDF.")
    return dimensions


def _existing_sig_field_names(pdf_path: Path) -> set[str]:
    names: set[str] = set()
    with open(pdf_path, "rb") as f:
        reader = PdfFileReader(f, strict=False)
        for sig in reader.embedded_signatures:
            if sig.field_name:
                names.add(sig.field_name)
        acroform = reader.root.get("/AcroForm")
        if acroform is not None:
            acroform = _deref(acroform)
            fields_arr = acroform.get("/Fields", []) if hasattr(acroform, "get") else []
            fields_arr = _deref(fields_arr)
            for ref in fields_arr:
                obj = _deref(ref)
                t = obj.get("/T") if hasattr(obj, "get") else None
                if t:
                    names.add(str(t))
    return names


def _next_unique_field_name(pdf_path: Path, base_name: str = "AssinaturaSerproID") -> str:
    existing = _existing_sig_field_names(pdf_path)
    if base_name not in existing:
        return base_name
    idx = 2
    while f"{base_name}_{idx}" in existing:
        idx += 1
    return f"{base_name}_{idx}"


def _read_page_dimensions(pdf_path: Path, page_index: int) -> tuple[float, float, int]:
    with open(pdf_path, "rb") as f:
        reader = PdfFileReader(f, strict=False)
        dims = iter_page_dimensions(reader)
        page_count = len(dims)
        clamped_page = max(0, min(page_index, page_count - 1))
        width, height = dims[clamped_page]
        return width, height, page_count


def validate_signed_pdf(
    pdf_path: str | Path,
    chain_files: list[Path] | None = None,
) -> ValidationSummary:
    """Valida criptograficamente a assinatura mais recente de um PDF."""
    target = Path(pdf_path)
    resolved_chain = chain_files if chain_files is not None else find_icp_brasil_chain_files()
    trust_roots = list(load_certs_from_pemder([str(p) for p in resolved_chain])) if resolved_chain else []
    vc = ValidationContext(trust_roots=trust_roots or None, allow_fetching=False)

    with open(target, "rb") as f:
        reader = PdfFileReader(f, strict=False)
        if not reader.embedded_signatures:
            raise SerproIDError(f"Nenhuma assinatura encontrada em {target.name}.")
        sig = reader.embedded_signatures[-1]
        status = validate_pdf_signature(sig, vc)
        signer_cn = ""
        if sig.signer_cert is not None:
            signer_cn = str(sig.signer_cert.subject.native.get("common_name") or "")
        return ValidationSummary(
            intact=bool(status.intact),
            valid=bool(status.valid),
            trusted=bool(status.trusted),
            bottom_line=bool(status.bottom_line),
            signer_cn=signer_cn,
            details=status.pretty_print_details(),
        )


def sign_pdf_with_signer(
    input_path: str | Path,
    output_path: str | Path,
    pdf_signer_obj: signers.Signer,
    config: SignatureConfig,
    signer_cn: str,
    chain_files: list[Path] | None = None,
) -> SignResult:
    """Assina um PDF usando um Signer do pyHanko (útil para SerproID e testes offline)."""
    src = Path(input_path).expanduser().resolve()
    dst = Path(output_path).expanduser().resolve()
    if not src.is_file():
        raise SerproIDError(f"Arquivo PDF de entrada não encontrado: {src}")

    dst.parent.mkdir(parents=True, exist_ok=True)
    field_name = config.field_name or _next_unique_field_name(src)

    stamp_style = None
    if config.visible:
        req_page = config.box.page if config.box else 0
        pw, ph, _ = _read_page_dimensions(src, req_page)
        raw_box = config.box or SignatureBox(
            page=req_page,
            x0=max(20.0, (pw - 320.0) / 2.0),
            y0=72.0,
            x1=min(pw - 20.0, (pw + 320.0) / 2.0),
            y1=142.0,
        )
        box = raw_box.clamped(pw, ph)
        field_spec = SigFieldSpec(
            sig_field_name=field_name,
            on_page=box.page,
            box=(box.x0, box.y0, box.x1, box.y1),
        )
        stamp_style = build_stamp_style(config, signer_cn, box.width, box.height)
    else:
        field_spec = SigFieldSpec(sig_field_name=field_name, on_page=0, box=None)

    meta = signers.PdfSignatureMetadata(
        field_name=field_name,
        md_algorithm="sha256",
        subfilter=SigSeedSubFilter.PADES,
        name=config.signer_display_name or signer_cn,
        location=config.location or None,
        reason=config.reason or None,
    )

    tmp_file = tempfile.NamedTemporaryFile(delete=False, suffix=".pdf")
    tmp_path = Path(tmp_file.name)
    tmp_file.close()

    try:
        with open(src, "rb") as inf, open(tmp_path, "wb") as outf:
            writer = IncrementalPdfFileWriter(inf, strict=False)
            pdf_signer = signers.PdfSigner(
                meta,
                signer=pdf_signer_obj,
                stamp_style=stamp_style,
                new_field_spec=field_spec,
            )
            pdf_signer.sign_pdf(writer, output=outf)

        validation = validate_signed_pdf(tmp_path, chain_files=chain_files)
        shutil.copy2(tmp_path, dst)
        return SignResult(
            output_path=dst,
            field_name=field_name,
            signer_cn=signer_cn,
            validation=validation,
        )
    finally:
        tmp_path.unlink(missing_ok=True)


def sign_pdf_with_serproid(
    input_path: str | Path,
    output_path: str | Path,
    config: SignatureConfig,
    lib_path: str | Path | None = None,
    chain_files: list[Path] | None = None,
    progress_callback: Callable[[str], None] | None = None,
) -> SignResult:
    """Assina um PDF usando o certificado em nuvem SerproID via PKCS#11 (libneoidp11.dylib)."""
    resolved_lib = find_pkcs11_library(lib_path)
    if resolved_lib is None:
        raise SerproIDError(
            "Biblioteca PKCS#11 do SerproID (libneoidp11.dylib) não encontrada no macOS."
        )

    resolved_chain = (
        chain_files
        if chain_files is not None
        else (find_icp_brasil_chain_files() if config.embed_chain else [])
    )
    ca_chain = list(load_certs_from_pemder([str(p) for p in resolved_chain])) if resolved_chain else []

    if progress_callback:
        progress_callback("Abrindo sessão PKCS#11 no SerproID...")

    with open_serproid_session(resolved_lib, slot_no=0, for_signing=True) as session:
        if config.cert_id_hex:
            cert_id = bytes.fromhex(config.cert_id_hex)
            signer = ph_p11.PKCS11Signer(
                pkcs11_session=session,
                cert_id=cert_id,
                key_id=cert_id,
                ca_chain=ca_chain,
                embed_roots=bool(ca_chain),
                use_raw_mechanism=True,
            )
        else:
            cert_objs = list(session.get_objects({Attribute.CLASS: ObjectClass.CERTIFICATE}))
            if not cert_objs:
                raise SerproIDError("Nenhum certificado encontrado no token SerproID.")
            cert_id = bytes(cert_objs[0][Attribute.ID])
            signer = ph_p11.PKCS11Signer(
                pkcs11_session=session,
                cert_id=cert_id,
                key_id=cert_id,
                ca_chain=ca_chain,
                embed_roots=bool(ca_chain),
                use_raw_mechanism=True,
            )

        # libneoidp11.dylib falha com AttributeTypeInvalid quando Attribute.SIGN=True está na query.
        signer.default_key_query_params = {Attribute.CLASS: ObjectClass.PRIVATE_KEY}

        signer_cn = str(
            signer.signing_cert.subject.native.get("common_name") or "Certificado SerproID"
        )
        if progress_callback:
            progress_callback(
                "Solicitação enviada ao SerproID! Aprove com o PIN no aplicativo do celular (janela de ~40s)..."
            )

        try:
            return sign_pdf_with_signer(
                input_path=input_path,
                output_path=output_path,
                pdf_signer_obj=signer,
                config=config,
                signer_cn=signer_cn,
                chain_files=resolved_chain,
            )
        except FunctionCancelled as exc:
            raise SerproIDTimeoutError(
                "A assinatura no SerproID expirou ou foi cancelada no celular "
                "(o módulo SerproID aguarda cerca de 40 segundos pela confirmação do PIN). "
                "Deixe o app SerproID aberto no celular e tente novamente."
            ) from exc
        except PKCS11Error as exc:
            raise SerproIDError(f"Erro PKCS#11 durante a assinatura no SerproID: {exc}") from exc
