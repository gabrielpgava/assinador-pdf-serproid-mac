from __future__ import annotations

import io
import platform
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

import pypdfium2 as pdfium
from pyhanko.pdf_utils import layout
from pyhanko.pdf_utils.incremental_writer import IncrementalPdfFileWriter
from pyhanko.pdf_utils.reader import PdfFileReader
from pyhanko.stamp import TextStamp

from serproid_pdf_signer.serproid import (
    SerproIDError,
    find_icp_brasil_chain_files,
    find_pkcs11_library,
)
from serproid_pdf_signer.signer import (
    SignatureBox,
    SignatureConfig,
    build_stamp_style,
)


@dataclass(frozen=True)
class PageInfo:
    """Dimensões de uma página do PDF em pontos (1 pt = 1/72 pol)."""

    index: int
    width_pt: float
    height_pt: float


@dataclass(frozen=True)
class PdfInspection:
    """Resumo estruturado de páginas, assinaturas existentes e posição sugerida."""

    path: str
    page_count: int
    pages: list[PageInfo]
    existing_signatures: list[str]
    suggested_box: dict[str, float | int]

    def to_dict(self) -> dict[str, Any]:
        return {
            "path": self.path,
            "page_count": self.page_count,
            "pages": [asdict(p) for p in self.pages],
            "existing_signatures": list(self.existing_signatures),
            "suggested_box": dict(self.suggested_box),
        }


def inspect_pdf(pdf_path: str | Path) -> PdfInspection:
    """Lê dimensões das páginas, campos de assinatura existentes e sugere caixa padrão."""
    target = Path(pdf_path).expanduser().resolve()
    if not target.is_file():
        raise SerproIDError(f"Arquivo PDF não encontrado: {target}")

    with open(target, "rb") as f:
        reader = PdfFileReader(f)
        kids = reader.root["/Pages"]["/Kids"]
        pages: list[PageInfo] = []
        for idx, page_ref in enumerate(kids):
            page_obj = page_ref.get_object()
            media_box = page_obj.get("/CropBox") or page_obj["/MediaBox"]
            x0, y0, x1, y1 = [float(v) for v in media_box]
            pages.append(
                PageInfo(
                    index=idx,
                    width_pt=round(abs(x1 - x0), 2),
                    height_pt=round(abs(y1 - y0), 2),
                )
            )
        existing_sigs = [
            str(sig.field_name or f"sig_{i}")
            for i, sig in enumerate(reader.embedded_signatures)
        ]

    last_page = pages[-1]
    box_w = min(320.0, max(120.0, last_page.width_pt - 40.0))
    box_h = 66.0
    x0 = round((last_page.width_pt - box_w) / 2.0, 2)
    y0 = 90.0 if last_page.height_pt > 180.0 else max(10.0, (last_page.height_pt - box_h) / 2.0)
    suggested = {
        "page": last_page.index,
        "x0": x0,
        "y0": round(y0, 2),
        "x1": round(x0 + box_w, 2),
        "y1": round(y0 + box_h, 2),
    }

    return PdfInspection(
        path=str(target),
        page_count=len(pages),
        pages=pages,
        existing_signatures=existing_sigs,
        suggested_box=suggested,
    )


def _resolve_page_index(page: int | str, page_count: int) -> int:
    if isinstance(page, str):
        if page.strip().lower() == "last":
            return page_count - 1
        page_num = int(page)
    else:
        page_num = int(page)
    if page_num < 0:
        page_num = page_count + page_num
    return max(0, min(page_num, page_count - 1))


def _apply_preview_stamp_bytes(
    src: Path,
    config: SignatureConfig,
    signer_cn: str,
) -> bytes:
    inspection = inspect_pdf(src)
    req_page = config.box.page if config.box else inspection.page_count - 1
    page_idx = _resolve_page_index(req_page, inspection.page_count)
    page_info = inspection.pages[page_idx]

    raw_box = config.box or SignatureBox(
        page=page_idx,
        x0=float(inspection.suggested_box["x0"]),
        y0=float(inspection.suggested_box["y0"]),
        x1=float(inspection.suggested_box["x1"]),
        y1=float(inspection.suggested_box["y1"]),
    )
    box = raw_box.clamped(page_info.width_pt, page_info.height_pt)
    style = build_stamp_style(config, signer_cn, box.width, box.height)
    now_str = datetime.now().astimezone().strftime("%d/%m/%Y %H:%M:%S %z")

    with open(src, "rb") as inf:
        writer = IncrementalPdfFileWriter(inf)
        stamp = TextStamp(
            writer=writer,
            style=style,
            box=layout.BoxConstraints(width=box.width, height=box.height),
            text_params={"ts": now_str},
        )
        stamp.apply(dest_page=page_idx, x=box.x0, y=box.y0)
        out_buf = io.BytesIO()
        writer.write(out_buf)
        return out_buf.getvalue()


def create_preview_pdf(
    pdf_path: str | Path,
    output_pdf: str | Path,
    config: SignatureConfig,
    signer_cn: str = "Assinante SerproID",
) -> Path:
    """Gera uma cópia do PDF com o carimbo visual posicionado (sem acionar o SerproID)."""
    src = Path(pdf_path).expanduser().resolve()
    dst = Path(output_pdf).expanduser().resolve()
    if not src.is_file():
        raise SerproIDError(f"Arquivo PDF não encontrado: {src}")
    dst.parent.mkdir(parents=True, exist_ok=True)
    stamped_bytes = _apply_preview_stamp_bytes(src, config, signer_cn)
    dst.write_bytes(stamped_bytes)
    return dst


def render_pdf_page_png(
    pdf_path: str | Path,
    output_png: str | Path,
    page: int | str = -1,
    scale: float = 2.0,
    preview_box: SignatureBox | None = None,
    signer_cn: str = "Assinante SerproID",
    extra_line: str = "Certificado ICP-Brasil (SerproID)",
    logo_path: str | None = None,
    show_border: bool = True,
) -> Path:
    """Renderiza uma página do PDF em PNG, opcionalmente com prévia da assinatura."""
    src = Path(pdf_path).expanduser().resolve()
    dst = Path(output_png).expanduser().resolve()
    if not src.is_file():
        raise SerproIDError(f"Arquivo PDF não encontrado: {src}")
    dst.parent.mkdir(parents=True, exist_ok=True)

    inspection = inspect_pdf(src)
    page_idx = _resolve_page_index(page, inspection.page_count)

    if preview_box is not None:
        cfg = SignatureConfig(
            visible=True,
            box=SignatureBox(
                page=page_idx,
                x0=preview_box.x0,
                y0=preview_box.y0,
                x1=preview_box.x1,
                y1=preview_box.y1,
            ),
            logo_path=logo_path,
            extra_line=extra_line,
            show_border=show_border,
        )
        pdf_bytes = _apply_preview_stamp_bytes(src, cfg, signer_cn)
        doc = pdfium.PdfDocument(pdf_bytes)
    else:
        doc = pdfium.PdfDocument(str(src))

    try:
        pdf_page = doc[page_idx]
        bitmap = pdf_page.render(scale=max(0.5, min(float(scale), 4.0)))
        pil_img = bitmap.to_pil()
        pil_img.save(dst, format="PNG")
    finally:
        doc.close()

    return dst


def check_environment(lib_path: str | Path | None = None) -> dict[str, Any]:
    """Verifica prontidão do ambiente macOS + SerproID Desktop + cadeia ICP-Brasil."""
    lib = find_pkcs11_library(lib_path)
    chain_files = find_icp_brasil_chain_files()
    sys_name = platform.system()
    return {
        "platform": sys_name,
        "is_macos": sys_name == "Darwin",
        "pkcs11_library": str(lib) if lib else None,
        "icp_brasil_chain_count": len(chain_files),
        "icp_brasil_chain_files": [str(p) for p in chain_files],
        "ready": lib is not None,
    }
