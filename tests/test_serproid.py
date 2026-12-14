from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID
from datetime import datetime, timedelta, timezone
from pkcs11.exceptions import FunctionCancelled

from serproid_pdf_signer.serproid import (
    SerproIDTimeoutError,
    find_icp_brasil_chain_files,
    find_pkcs11_library,
)
from serproid_pdf_signer.signer import SignatureConfig, sign_pdf_with_serproid
from tests.test_signer import _create_minimal_pdf


def test_find_pkcs11_library_env_override(tmp_path: Path, monkeypatch):
    fake_dylib = tmp_path / "libneoidp11.dylib"
    fake_dylib.write_bytes(b"fake")
    monkeypatch.setenv("SERPROID_PKCS11_LIB", str(fake_dylib))
    found = find_pkcs11_library()
    assert found == fake_dylib


def test_find_icp_brasil_chain_files_deduplicates(tmp_path: Path):
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "CA Teste")])
    now = datetime.now(timezone.utc)
    cert = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(key.public_key())
        .serial_number(12345)
        .not_valid_before(now - timedelta(days=1))
        .not_valid_after(now + timedelta(days=30))
        .sign(key, hashes.SHA256())
    )
    pem_bytes = cert.public_bytes(serialization.Encoding.PEM)

    dir_a = tmp_path / "a"
    dir_b = tmp_path / "b"
    dir_a.mkdir()
    dir_b.mkdir()
    (dir_a / "ca.crt").write_bytes(pem_bytes)
    (dir_b / "ca_copy.crt").write_bytes(pem_bytes)

    files = find_icp_brasil_chain_files([dir_a, dir_b])
    assert len(files) == 1


def test_sign_pdf_with_serproid_timeout_maps_function_cancelled(tmp_path: Path):
    fake_dylib = tmp_path / "libneoidp11.dylib"
    fake_dylib.write_bytes(b"fake")
    pdf_in = _create_minimal_pdf(tmp_path / "doc.pdf", pages=1)
    pdf_out = tmp_path / "doc_out.pdf"

    fake_session = MagicMock()
    fake_session.__enter__.return_value = fake_session
    fake_session.__exit__.return_value = False

    fake_pkcs11_signer = MagicMock()
    fake_pkcs11_signer.signing_cert.subject.native = {"common_name": "Titular Teste"}

    with (
        patch("serproid_pdf_signer.signer.open_serproid_session", return_value=fake_session),
        patch("serproid_pdf_signer.signer.ph_p11.PKCS11Signer", return_value=fake_pkcs11_signer),
        patch("serproid_pdf_signer.signer.sign_pdf_with_signer", side_effect=FunctionCancelled()),
    ):
        with pytest.raises(SerproIDTimeoutError) as exc_info:
            sign_pdf_with_serproid(
                pdf_in,
                pdf_out,
                SignatureConfig(cert_id_hex="0102"),
                lib_path=fake_dylib,
                chain_files=[],
            )
    assert "40 segundos" in str(exc_info.value)
