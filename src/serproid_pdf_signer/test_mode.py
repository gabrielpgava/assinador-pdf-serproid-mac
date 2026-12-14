from __future__ import annotations

import tempfile
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID
from pyhanko.sign import signers


@dataclass(frozen=True)
class TestModeContext:
    """Contexto efêmero para testar posicionamento e assinatura sem SerproID."""

    work_dir: Path
    sample_pdf: Path
    cert_pem: Path
    key_pem: Path
    signer_cn: str

    def load_signer(self) -> signers.SimpleSigner:
        return signers.SimpleSigner.load(
            str(self.key_pem),
            str(self.cert_pem),
            key_passphrase=None,
        )


def _pdf_escape(text: str) -> str:
    safe = text.encode("latin-1", "replace").decode("latin-1")
    return safe.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def create_sample_pdf(path: Path) -> Path:
    """Gera um PDF A4 de 2 páginas limpo para testes de posicionamento e assinatura."""
    page1_stream = "\n".join(
        [
            "q",
            "0.11 0.30 0.85 rg",
            "0 760 595 82 re f",
            "1 1 1 rg",
            "BT /F2 18 Tf 48 798 Td (" + _pdf_escape("Assinador PDF SerproID - Documento de Teste") + ") Tj ET",
            "BT /F1 10 Tf 48 778 Td (" + _pdf_escape("Ambiente de demonstracao local (sem validade juridica)") + ") Tj ET",
            "0.12 0.14 0.18 rg",
            "BT /F2 13 Tf 48 710 Td (" + _pdf_escape("1. Objetivo deste arquivo") + ") Tj ET",
            "BT /F1 11 Tf 48 684 Td (" + _pdf_escape("Este PDF de 2 paginas foi gerado automaticamente pelo Modo de Teste.") + ") Tj ET",
            "BT /F1 11 Tf 48 666 Td (" + _pdf_escape("Voce pode arrastar, redimensionar, anexar um logo e assinar usando") + ") Tj ET",
            "BT /F1 11 Tf 48 648 Td (" + _pdf_escape("um certificado RSA local efemero, sem precisar aprovar PIN no celular.") + ") Tj ET",
            "0.85 0.88 0.93 rg",
            "48 618 499 1 re f",
            "0.35 0.40 0.48 rg",
            "BT /F1 10 Tf 48 592 Td (" + _pdf_escape("Navegue ate a Pagina 2 para testar o posicionamento sobre a linha de assinatura.") + ") Tj ET",
            "BT /F1 9 Tf 48 44 Td (" + _pdf_escape("Pagina 1 de 2") + ") Tj ET",
            "Q",
        ]
    ).encode("latin-1")

    page2_stream = "\n".join(
        [
            "q",
            "0.11 0.30 0.85 rg",
            "0 780 595 62 re f",
            "1 1 1 rg",
            "BT /F2 15 Tf 48 804 Td (" + _pdf_escape("Declaracao e Assinatura (Pagina 2)") + ") Tj ET",
            "0.12 0.14 0.18 rg",
            "BT /F1 11 Tf 48 724 Td (" + _pdf_escape("Posicione o quadro da assinatura acima da linha abaixo antes de assinar:") + ") Tj ET",
            "0.25 0.30 0.38 RG 1.2 w",
            "132 430 m 463 430 l S",
            "0.12 0.14 0.18 rg",
            "BT /F2 11 Tf 210 410 Td (" + _pdf_escape("Assinante de Teste (Modo de Teste)") + ") Tj ET",
            "0.40 0.45 0.52 rg",
            "BT /F1 9 Tf 198 394 Td (" + _pdf_escape("Certificado RSA efemero - apenas para testes") + ") Tj ET",
            "BT /F1 9 Tf 48 44 Td (" + _pdf_escape("Pagina 2 de 2") + ") Tj ET",
            "Q",
        ]
    ).encode("latin-1")

    objects: list[bytes] = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R 5 0 R] /Count 2 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Resources << /Font << /F1 7 0 R /F2 8 0 R >> >> /Contents 4 0 R >>",
        f"<< /Length {len(page1_stream)} >>\nstream\n".encode("ascii") + page1_stream + b"\nendstream",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Resources << /Font << /F1 7 0 R /F2 8 0 R >> >> /Contents 6 0 R >>",
        f"<< /Length {len(page2_stream)} >>\nstream\n".encode("ascii") + page2_stream + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >>",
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
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(bytes(buf))
    return path


def create_ephemeral_test_identity(
    work_dir: Path,
) -> tuple[signers.SimpleSigner, Path, Path, str]:
    """Cria uma identidade RSA-2048 efêmera para assinatura em modo de teste."""
    signer_cn = "Certificado de Teste Local (Sem Validade Juridica)"
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    subject = issuer = x509.Name(
        [
            x509.NameAttribute(NameOID.COUNTRY_NAME, "BR"),
            x509.NameAttribute(NameOID.ORGANIZATION_NAME, "Modo de Teste"),
            x509.NameAttribute(NameOID.COMMON_NAME, signer_cn),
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
        .not_valid_after(now + timedelta(days=30))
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

    work_dir.mkdir(parents=True, exist_ok=True)
    key_pem = work_dir / "test_key.pem"
    cert_pem = work_dir / "test_cert.pem"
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
    return simple_signer, cert_pem, key_pem, signer_cn


def prepare_test_mode() -> TestModeContext:
    """Prepara diretório temporário com PDF de demonstração e certificado efêmero."""
    work_dir = Path(tempfile.mkdtemp(prefix="serproid-test-mode-"))
    sample_pdf = create_sample_pdf(work_dir / "documento_teste.pdf")
    _, cert_pem, key_pem, signer_cn = create_ephemeral_test_identity(work_dir)
    return TestModeContext(
        work_dir=work_dir,
        sample_pdf=sample_pdf,
        cert_pem=cert_pem,
        key_pem=key_pem,
        signer_cn=signer_cn,
    )
