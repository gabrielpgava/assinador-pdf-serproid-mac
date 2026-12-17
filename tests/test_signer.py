from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID
import pytest
from PIL import Image, ImageDraw
from pyhanko.pdf_utils.misc import PdfStrictReadError
from pyhanko.pdf_utils.reader import PdfFileReader
from pyhanko.sign import signers

from serproid_pdf_signer.pdf_tools import create_preview_pdf, inspect_pdf
from serproid_pdf_signer.signer import (
    SignatureBox,
    SignatureConfig,
    sign_pdf_with_signer,
    validate_signed_pdf,
)


def _create_minimal_pdf(path: Path, pages: int = 2) -> Path:
    """Cria um PDF válido mínimo com N páginas A4 sem dependências externas."""
    objects: list[bytes] = []

    # 1: Catalog, 2: Pages
    kids_refs = " ".join(f"{3 + i * 2} 0 R" for i in range(pages))
    objects.append(b"<< /Type /Catalog /Pages 2 0 R >>")
    objects.append(f"<< /Type /Pages /Kids [{kids_refs}] /Count {pages} >>".encode("ascii"))

    for i in range(pages):
        page_num = 3 + i * 2
        content_num = page_num + 1
        objects.append(
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] "
            f"/Resources << >> /Contents {content_num} 0 R >>".encode("ascii")
        )
        stream_data = b"q Q"
        objects.append(
            f"<< /Length {len(stream_data)} >>\nstream\n".encode("ascii")
            + stream_data
            + b"\nendstream"
        )

    buf = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for idx, body in enumerate(objects, start=1):
        offsets.append(len(buf))
        buf.extend(f"{idx} 0 obj\n".encode("ascii"))
        buf.extend(body)
        buf.extend(b"\nendobj\n")

    xref_pos = len(buf)
    buf.extend(f"xref\n0 {len(objects) + 1}\n".encode("ascii"))
    buf.extend(b"0000000000 65535 f \n")
    for off in offsets[1:]:
        buf.extend(f"{off:010d} 00000 n \n".encode("ascii"))
    buf.extend(
        f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode(
            "ascii"
        )
    )
    path.write_bytes(bytes(buf))
    return path


def _create_test_identity(tmp_dir: Path) -> tuple[signers.SimpleSigner, Path]:
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    subject = issuer = x509.Name(
        [
            x509.NameAttribute(NameOID.COUNTRY_NAME, "BR"),
            x509.NameAttribute(NameOID.ORGANIZATION_NAME, "Teste Local"),
            x509.NameAttribute(NameOID.COMMON_NAME, "Assinante Teste"),
        ]
    )
    now = datetime.now(timezone.utc)
    cert = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(issuer)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(days=1))
        .not_valid_after(now + timedelta(days=365))
        .add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True)
        .add_extension(
            x509.KeyUsage(
                digital_signature=True,
                content_commitment=True,
                key_encipherment=False,
                data_encipherment=False,
                key_agreement=False,
                key_cert_sign=True,
                crl_sign=True,
                encipher_only=False,
                decipher_only=False,
            ),
            critical=True,
        )
        .sign(key, hashes.SHA256())
    )

    key_pem = tmp_dir / "test_key.pem"
    cert_pem = tmp_dir / "test_cert.pem"
    key_pem.write_bytes(
        key.private_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PrivateFormat.PKCS8,
            encryption_algorithm=serialization.NoEncryption(),
        )
    )
    cert_pem.write_bytes(cert.public_bytes(serialization.Encoding.PEM))

    simple_signer = signers.SimpleSigner.load(
        str(key_pem), str(cert_pem), key_passphrase=None
    )
    return simple_signer, cert_pem


def _create_test_logo(path: Path) -> Path:
    img = Image.new("RGBA", (128, 128), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    draw.ellipse((8, 8, 120, 120), fill=(37, 99, 235, 255))
    draw.rectangle((42, 42, 86, 86), fill=(255, 255, 255, 255))
    img.save(path, format="PNG")
    return path


def test_visible_with_logo_without_logo_invisible_and_multisig(tmp_path: Path):
    pdf_in = _create_minimal_pdf(tmp_path / "doc.pdf", pages=2)
    logo_png = _create_test_logo(tmp_path / "logo.png")
    signer, cert_pem = _create_test_identity(tmp_path)

    # 1. Visível COM logo transparente RGBA
    out_logo = tmp_path / "doc_logo.pdf"
    res1 = sign_pdf_with_signer(
        pdf_in,
        out_logo,
        signer,
        SignatureConfig(
            visible=True,
            box=SignatureBox(page=1, x0=137.0, y0=90.0, x1=457.0, y1=156.0),
            logo_path=str(logo_png),
            reason="Teste com logo",
            location="Teste - SC",
        ),
        signer_cn="Assinante Teste",
        chain_files=[cert_pem],
    )
    assert res1.output_path.is_file()
    assert res1.field_name == "AssinaturaSerproID"
    assert res1.validation is not None
    assert res1.validation.intact and res1.validation.valid and res1.validation.trusted

    # 2. Visível SEM logo
    out_nologo = tmp_path / "doc_nologo.pdf"
    res2 = sign_pdf_with_signer(
        pdf_in,
        out_nologo,
        signer,
        SignatureConfig(
            visible=True,
            box=SignatureBox(page=0, x0=50.0, y0=50.0, x1=350.0, y1=110.0),
            logo_path=None,
            show_border=False,
        ),
        signer_cn="Assinante Teste",
        chain_files=[cert_pem],
    )
    assert res2.validation is not None
    assert res2.validation.intact and res2.validation.valid and res2.validation.trusted

    # 3. Invisível
    out_invis = tmp_path / "doc_invis.pdf"
    res3 = sign_pdf_with_signer(
        pdf_in,
        out_invis,
        signer,
        SignatureConfig(visible=False),
        signer_cn="Assinante Teste",
        chain_files=[cert_pem],
    )
    assert res3.validation is not None
    assert res3.validation.intact and res3.validation.valid

    # 4. Segunda assinatura em PDF já assinado (incrementa nome do campo)
    out_multi = tmp_path / "doc_multi.pdf"
    res4 = sign_pdf_with_signer(
        out_logo,
        out_multi,
        signer,
        SignatureConfig(
            visible=True,
            box=SignatureBox(page=0, x0=100.0, y0=100.0, x1=420.0, y1=166.0),
        ),
        signer_cn="Assinante Teste",
        chain_files=[cert_pem],
    )
    assert res4.field_name == "AssinaturaSerproID_2"
    inspection = inspect_pdf(out_multi)
    assert inspection.existing_signatures == ["AssinaturaSerproID", "AssinaturaSerproID_2"]
    val_last = validate_signed_pdf(out_multi, chain_files=[cert_pem])
    assert val_last.intact and val_last.valid and val_last.trusted


def _create_orphaned_generation_pdf(path: Path) -> Path:
    """Cria um PDF mínimo com objeto 234 em geração 1 sem instrução free prévia da geração 0."""
    objects = [
        (1, 0, b"<< /Type /Catalog /Pages 2 0 R >>"),
        (2, 0, b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>"),
        (
            3,
            0,
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Resources << >> /Contents 234 1 R >>",
        ),
        (234, 1, b"<< /Length 3 >>\nstream\nq Q\nendstream"),
    ]
    buf = bytearray(b"%PDF-1.4\n")
    offsets: dict[int, tuple[int, int]] = {}
    for idnum, gen, body in objects:
        offsets[idnum] = (len(buf), gen)
        buf.extend(f"{idnum} {gen} obj\n".encode("ascii"))
        buf.extend(body)
        buf.extend(b"\nendobj\n")

    xref_pos = len(buf)
    buf.extend(b"xref\n0 4\n")
    buf.extend(b"0000000000 65535 f \n")
    for obj_id in (1, 2, 3):
        off, gen = offsets[obj_id]
        buf.extend(f"{off:010d} {gen:05d} n \n".encode("ascii"))
    buf.extend(b"234 1\n")
    off, gen = offsets[234]
    buf.extend(f"{off:010d} {gen:05d} n \n".encode("ascii"))
    buf.extend(
        f"trailer\n<< /Size 235 /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode("ascii")
    )
    path.write_bytes(bytes(buf))
    return path


def _create_nested_pages_inherited_mediabox_pdf(path: Path) -> Path:
    """Cria um PDF de 2 páginas com nó /Pages intermediário e /MediaBox herdado da raiz /Pages."""
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /MediaBox [0 0 612 792] /Kids [3 0 R] /Count 2 >>",
        b"<< /Type /Pages /Parent 2 0 R /Kids [4 0 R 6 0 R] /Count 2 >>",
        b"<< /Type /Page /Parent 3 0 R /Resources << >> /Contents 5 0 R >>",
        b"<< /Length 3 >>\nstream\nq Q\nendstream",
        b"<< /Type /Page /Parent 3 0 R /Resources << >> /Contents 7 0 R >>",
        b"<< /Length 3 >>\nstream\nq Q\nendstream",
    ]
    buf = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for idx, body in enumerate(objects, start=1):
        offsets.append(len(buf))
        buf.extend(f"{idx} 0 obj\n".encode("ascii"))
        buf.extend(body)
        buf.extend(b"\nendobj\n")

    xref_pos = len(buf)
    buf.extend(f"xref\n0 {len(objects) + 1}\n".encode("ascii"))
    buf.extend(b"0000000000 65535 f \n")
    for off in offsets[1:]:
        buf.extend(f"{off:010d} 00000 n \n".encode("ascii"))
    buf.extend(
        f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode(
            "ascii"
        )
    )
    path.write_bytes(bytes(buf))
    return path


def test_non_strict_orphaned_generation_pdf_can_be_inspected_previewed_signed_and_validated(
    tmp_path: Path,
):
    pdf_in = _create_orphaned_generation_pdf(tmp_path / "orphaned_gen.pdf")
    signer, cert_pem = _create_test_identity(tmp_path)

    with open(pdf_in, "rb") as f:
        with pytest.raises(PdfStrictReadError, match="orphaned generation"):
            PdfFileReader(f, strict=True)

    inspection = inspect_pdf(pdf_in)
    assert inspection.page_count == 1
    assert inspection.pages[0].width_pt == 595.0
    assert inspection.pages[0].height_pt == 842.0

    preview_out = create_preview_pdf(
        pdf_in,
        tmp_path / "preview.pdf",
        SignatureConfig(
            visible=True,
            box=SignatureBox(page=0, x0=50.0, y0=50.0, x1=350.0, y1=110.0),
        ),
        signer_cn="Assinante Teste",
    )
    assert preview_out.is_file()

    out_1 = tmp_path / "signed_1.pdf"
    res_1 = sign_pdf_with_signer(
        pdf_in,
        out_1,
        signer,
        SignatureConfig(
            visible=True,
            box=SignatureBox(page=0, x0=50.0, y0=50.0, x1=350.0, y1=110.0),
        ),
        signer_cn="Assinante Teste",
        chain_files=[cert_pem],
    )
    assert res_1.field_name == "AssinaturaSerproID"
    assert res_1.validation is not None
    assert res_1.validation.intact and res_1.validation.valid and res_1.validation.trusted

    out_2 = tmp_path / "signed_2.pdf"
    res_2 = sign_pdf_with_signer(
        out_1,
        out_2,
        signer,
        SignatureConfig(
            visible=True,
            box=SignatureBox(page=0, x0=50.0, y0=130.0, x1=350.0, y1=190.0),
        ),
        signer_cn="Assinante Teste",
        chain_files=[cert_pem],
    )
    assert res_2.field_name == "AssinaturaSerproID_2"
    val_2 = validate_signed_pdf(out_2, chain_files=[cert_pem])
    assert val_2.intact and val_2.valid and val_2.trusted


def test_nested_page_tree_with_inherited_mediabox(tmp_path: Path):
    pdf_in = _create_nested_pages_inherited_mediabox_pdf(tmp_path / "nested_pages.pdf")
    signer, cert_pem = _create_test_identity(tmp_path)

    inspection = inspect_pdf(pdf_in)
    assert inspection.page_count == 2
    assert [(p.width_pt, p.height_pt) for p in inspection.pages] == [
        (612.0, 792.0),
        (612.0, 792.0),
    ]

    out_pdf = tmp_path / "nested_signed.pdf"
    res = sign_pdf_with_signer(
        pdf_in,
        out_pdf,
        signer,
        SignatureConfig(
            visible=True,
            box=SignatureBox(page=1, x0=60.0, y0=60.0, x1=360.0, y1=120.0),
        ),
        signer_cn="Assinante Teste",
        chain_files=[cert_pem],
    )
    assert res.validation is not None
    assert res.validation.intact and res.validation.valid and res.validation.trusted
