from __future__ import annotations

import sys
from pathlib import Path

APP_NAME = "SerproID PDF Signer"
APP_SLUG = "serproid-pdf-signer"
APP_BUNDLE_ID = "com.idealopposite.serproid-pdf-signer"
APP_TAGLINE = "Assinatura digital de PDFs no macOS com SerproID (ICP-Brasil)"

DEVELOPER_NAME = "Ideal Opposite"
DEVELOPER_URL = "https://idealopposite.com"
REPO_URL = "https://github.com/gabrielpgava/serproid-pdf-signer-mac"

LICENSE_NAME = "PolyForm Shield License 1.0.0"
LICENSE_URL = "https://polyformproject.org/licenses/shield/1.0.0"
COPYRIGHT_TEXT = "Copyright © 2026 Ideal Opposite"


def asset_path(name: str) -> Path:
    """Resolve caminho de assets em execução normal ou pacote PyInstaller (.app)."""
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        frozen_candidate = Path(sys._MEIPASS) / "serproid_pdf_signer" / "assets" / name
        if frozen_candidate.exists():
            return frozen_candidate
    return Path(__file__).resolve().parent / "assets" / name
