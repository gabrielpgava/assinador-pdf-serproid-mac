"""Assinador PDF SerproID — Assinador de PDFs para macOS com SerproID (ICP-Brasil / PKCS#11)."""

import warnings

warnings.filterwarnings(
    "ignore",
    message=r".*DSA is deprecated.*",
    module=r"pyhanko\.sign\.signers\.pdf_cms",
)

__all__ = ["__version__"]
__version__ = "0.1.2"
