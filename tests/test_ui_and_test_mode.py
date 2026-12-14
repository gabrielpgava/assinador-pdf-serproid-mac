from __future__ import annotations

import json
from pathlib import Path

from serproid_pdf_signer.cli import main
from serproid_pdf_signer.metadata import (
    APP_NAME,
    DEVELOPER_NAME,
    DEVELOPER_URL,
    RELEASES_API_URL,
    REPO_URL,
    asset_path,
)
from serproid_pdf_signer.signer import SignatureConfig, sign_pdf_with_signer
from serproid_pdf_signer.test_mode import prepare_test_mode


def test_metadata_and_bundled_icons():
    assert APP_NAME == "Assinador PDF SerproID"
    assert DEVELOPER_NAME == "Ideal Opposite"
    assert DEVELOPER_URL == "https://idealopposite.com"
    assert REPO_URL == "https://github.com/gabrielpgava/assinador-pdf-serproid-mac"
    assert RELEASES_API_URL == "https://api.github.com/repos/gabrielpgava/assinador-pdf-serproid-mac/releases/latest"
    assert asset_path("icon.png").is_file()
    assert asset_path("AppIcon.icns").is_file()


def test_test_mode_prepares_pdf_and_signs_offline(tmp_path: Path):
    ctx = prepare_test_mode()
    assert ctx.sample_pdf.is_file()
    out_pdf = tmp_path / "signed_test.pdf"
    res = sign_pdf_with_signer(
        ctx.sample_pdf,
        out_pdf,
        ctx.load_signer(),
        SignatureConfig(visible=True),
        signer_cn=ctx.signer_cn,
        chain_files=[ctx.cert_pem],
    )
    assert res.output_path.is_file()
    assert res.validation is not None
    assert res.validation.intact and res.validation.valid and res.validation.trusted


def test_cli_test_sample_and_test_sign_json(tmp_path: Path, capsys):
    sample_pdf = tmp_path / "sample.pdf"
    rc1 = main(["test-sample", "--out", str(sample_pdf), "--json"])
    assert rc1 == 0
    out1 = json.loads(capsys.readouterr().out)
    assert Path(out1["sample_pdf"]).is_file()

    signed_pdf = tmp_path / "sample_assinado.pdf"
    rc2 = main(
        [
            "test-sign",
            str(sample_pdf),
            "-o",
            str(signed_pdf),
            "--page",
            "last",
            "--box",
            "137,90,457,156",
            "--json",
        ]
    )
    assert rc2 == 0
    out2 = json.loads(capsys.readouterr().out)
    assert Path(out2["output_path"]).is_file()
    assert out2["validation"]["intact"] is True
    assert out2["validation"]["valid"] is True
    assert out2["validation"]["trusted"] is True
