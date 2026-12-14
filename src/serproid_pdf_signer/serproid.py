from __future__ import annotations

import hashlib
import os
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Iterator

import pkcs11
from asn1crypto import x509 as asn1_x509
from pkcs11 import Attribute, ObjectClass, PROTECTED_AUTH
from pkcs11.exceptions import PKCS11Error
from pyhanko.keys import load_cert_from_pemder
from pyhanko.sign import pkcs11 as ph_p11

DEFAULT_MACOS_LIB_PATHS: tuple[Path, ...] = (
    Path("/Applications/SerproID Desktop.app/Contents/app/tools/macos/libneoidp11.dylib"),
    Path("/Applications/SerproID Desktop.app/Contents/Java/tools/macos/libneoidp11.dylib"),
    Path("/Applications/NeoID Desktop.app/Contents/app/tools/macos/libneoidp11.dylib"),
    Path("/Applications/NeoID Desktop.app/Contents/Java/tools/macos/libneoidp11.dylib"),
)

DEFAULT_CHAIN_DIRS: tuple[Path, ...] = (
    Path("/Applications/SerproID Desktop.app/Contents/Java/tools"),
    Path("/Applications/SerproID Desktop.app/Contents/app/tools"),
    Path("/Applications/NeoID Desktop.app/Contents/Java/tools"),
    Path("/Applications/NeoID Desktop.app/Contents/app/tools"),
)


class SerproIDError(RuntimeError):
    """Erro operacional na comunicação com o módulo PKCS#11 do SerproID."""


class SerproIDTimeoutError(SerproIDError):
    """Tempo limite excedido aguardando a aprovação do PIN no aplicativo SerproID."""


@dataclass(frozen=True)
class SerproCertificate:
    """Metadados de um certificado disponível no token SerproID."""

    label: str
    common_name: str
    issuer_cn: str
    cert_id_hex: str
    serial_hex: str
    not_before: datetime
    not_after: datetime
    has_private_key: bool

    @property
    def display_label(self) -> str:
        valid_until = self.not_after.strftime("%d/%m/%Y")
        return f"{self.common_name} (válido até {valid_until})"


def find_pkcs11_library(explicit_path: str | Path | None = None) -> Path | None:
    """Localiza a biblioteca PKCS#11 (`libneoidp11.dylib`) do SerproID no macOS."""
    candidates: list[Path] = []
    if explicit_path:
        candidates.append(Path(explicit_path).expanduser())
    env_path = os.environ.get("SERPROID_PKCS11_LIB")
    if env_path:
        candidates.append(Path(env_path).expanduser())
    candidates.extend(DEFAULT_MACOS_LIB_PATHS)

    for path in candidates:
        if path.is_file():
            return path
    return None


def find_icp_brasil_chain_files(chain_dirs: tuple[Path, ...] | list[Path] | None = None) -> list[Path]:
    """Coleta certificados da cadeia ICP-Brasil instalados com o SerproID Desktop, sem duplicatas."""
    dirs = list(chain_dirs) if chain_dirs is not None else list(DEFAULT_CHAIN_DIRS)
    seen_hashes: set[str] = set()
    result: list[Path] = []

    for directory in dirs:
        if not directory.is_dir():
            continue
        for path in sorted(directory.iterdir()):
            if not path.is_file() or path.suffix.lower() not in {".crt", ".cer", ".pem"}:
                continue
            try:
                cert = load_cert_from_pemder(str(path))
                digest = hashlib.sha256(cert.dump()).hexdigest()
            except Exception:
                continue
            if digest not in seen_hashes:
                seen_hashes.add(digest)
                result.append(path)
    return result


@contextmanager
def open_serproid_session(
    lib_path: str | Path | None = None,
    slot_no: int = 0,
    *,
    for_signing: bool = False,
) -> Iterator[pkcs11.Session]:
    """Abre uma sessão PKCS#11 no slot do SerproID."""
    resolved = find_pkcs11_library(lib_path)
    if resolved is None:
        raise SerproIDError(
            "Biblioteca PKCS#11 do SerproID (libneoidp11.dylib) não encontrada. "
            "Instale o SerproID Desktop em /Applications ou defina SERPROID_PKCS11_LIB."
        )

    try:
        lib = pkcs11.lib(str(resolved))
        slots = lib.get_slots(token_present=True)
    except PKCS11Error as exc:
        raise SerproIDError(f"Não foi possível inicializar o módulo SerproID ({resolved}): {exc}") from exc

    if not slots or slot_no >= len(slots):
        raise SerproIDError(
            "Nenhum token SerproID ativo encontrado. Verifique se o SerproID Desktop está instalado e autenticado."
        )

    if not for_signing:
        try:
            with ph_p11.open_pkcs11_session(str(resolved), slot_no=slot_no, user_pin=None) as session:
                yield session
                return
        except PKCS11Error as exc:
            raise SerproIDError(f"Erro ao abrir sessão de leitura no SerproID: {exc}") from exc

    try:
        with ph_p11.open_pkcs11_session(str(resolved), slot_no=slot_no, user_pin=PROTECTED_AUTH) as session:
            yield session
            return
    except PKCS11Error:
        try:
            with ph_p11.open_pkcs11_session(str(resolved), slot_no=slot_no, user_pin=None) as session:
                yield session
                return
        except PKCS11Error as exc:
            raise SerproIDError(f"Erro ao abrir sessão de assinatura no SerproID: {exc}") from exc


def list_certificates(lib_path: str | Path | None = None) -> list[SerproCertificate]:
    """Lista os certificados disponíveis no token PKCS#11 do SerproID."""
    certs: list[SerproCertificate] = []
    with open_serproid_session(lib_path, slot_no=0, for_signing=False) as session:
        key_ids = {
            bytes(k[Attribute.ID])
            for k in session.get_objects({Attribute.CLASS: ObjectClass.PRIVATE_KEY})
        }
        for cert_obj in session.get_objects({Attribute.CLASS: ObjectClass.CERTIFICATE}):
            der = bytes(cert_obj[Attribute.VALUE])
            parsed = asn1_x509.Certificate.load(der)
            cert_id = bytes(cert_obj[Attribute.ID])
            label = str(cert_obj[Attribute.LABEL] or "")
            subject_cn = str(parsed.subject.native.get("common_name") or label or "Certificado SerproID")
            issuer_cn = str(parsed.issuer.native.get("common_name") or "")
            validity = parsed["tbs_certificate"]["validity"]
            not_before = validity["not_before"].native
            not_after = validity["not_after"].native
            serial_int = parsed.serial_number
            serial_hex = format(serial_int, "x")
            certs.append(
                SerproCertificate(
                    label=label,
                    common_name=subject_cn,
                    issuer_cn=issuer_cn,
                    cert_id_hex=cert_id.hex(),
                    serial_hex=serial_hex,
                    not_before=not_before,
                    not_after=not_after,
                    has_private_key=cert_id in key_ids,
                )
            )
    return certs
