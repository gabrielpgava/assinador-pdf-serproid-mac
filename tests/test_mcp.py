from __future__ import annotations

import json
from pathlib import Path

from PIL import Image

from serproid_pdf_signer.mcp_server import McpServer
from serproid_pdf_signer.signer import SignatureConfig, sign_pdf_with_signer
from tests.test_signer import _create_minimal_pdf, _create_test_identity, _create_test_logo


def test_mcp_initialize_and_tools_list():
    server = McpServer()
    init_resp = server.handle_request(
        {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2024-11-05"}}
    )
    assert init_resp is not None
    assert init_resp["result"]["serverInfo"]["name"] == "assinador-pdf-serproid"
    assert init_resp["result"]["serverInfo"]["title"] == "Assinador PDF SerproID"

    list_resp = server.handle_request({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
    assert list_resp is not None
    tool_names = {t["name"] for t in list_resp["result"]["tools"]}
    assert tool_names == {
        "serproid_check_environment",
        "serproid_list_certificates",
        "pdf_inspect",
        "pdf_render_page",
        "pdf_preview_signature",
        "pdf_sign_serproid",
        "pdf_validate_signature",
    }


def test_mcp_inspect_render_preview_validate_and_confinement(tmp_path: Path):
    allowed_dir = tmp_path / "workspace"
    allowed_dir.mkdir()
    outside_pdf = _create_minimal_pdf(tmp_path / "outside.pdf", pages=1)
    pdf_in = _create_minimal_pdf(allowed_dir / "sample.pdf", pages=2)
    logo_png = _create_test_logo(allowed_dir / "logo.png")

    server = McpServer(allowed_roots=[allowed_dir])

    # 1. pdf_inspect
    resp_inspect = server.handle_request(
        {
            "jsonrpc": "2.0",
            "id": 10,
            "method": "tools/call",
            "params": {"name": "pdf_inspect", "arguments": {"pdf_path": str(pdf_in)}},
        }
    )
    assert resp_inspect is not None
    assert resp_inspect["result"]["isError"] is False
    inspect_data = json.loads(resp_inspect["result"]["content"][0]["text"])
    assert inspect_data["page_count"] == 2
    assert inspect_data["pages"][1]["width_pt"] == 595.0

    # 2. pdf_render_page com carimbo + logo
    out_png = allowed_dir / "preview.png"
    resp_render = server.handle_request(
        {
            "jsonrpc": "2.0",
            "id": 11,
            "method": "tools/call",
            "params": {
                "name": "pdf_render_page",
                "arguments": {
                    "pdf_path": str(pdf_in),
                    "output_png": str(out_png),
                    "page": "last",
                    "box": [137, 90, 457, 156],
                    "logo_path": str(logo_png),
                    "signer_cn": "Assinante Teste",
                },
            },
        }
    )
    assert resp_render is not None
    assert resp_render["result"]["isError"] is False
    assert out_png.is_file() and out_png.stat().st_size > 1000
    with Image.open(out_png) as img:
        assert img.width > 500 and img.height > 800

    # 3. pdf_preview_signature
    out_prev_pdf = allowed_dir / "preview.pdf"
    resp_prev = server.handle_request(
        {
            "jsonrpc": "2.0",
            "id": 12,
            "method": "tools/call",
            "params": {
                "name": "pdf_preview_signature",
                "arguments": {
                    "input_path": str(pdf_in),
                    "output_path": str(out_prev_pdf),
                    "page": "last",
                    "logo_path": str(logo_png),
                },
            },
        }
    )
    assert resp_prev is not None
    assert resp_prev["result"]["isError"] is False
    assert out_prev_pdf.is_file() and out_prev_pdf.stat().st_size > pdf_in.stat().st_size

    # 4. pdf_validate_signature (em PDF assinado localmente)
    signer, cert_pem = _create_test_identity(tmp_path)
    signed_pdf = allowed_dir / "signed.pdf"
    sign_pdf_with_signer(
        pdf_in,
        signed_pdf,
        signer,
        SignatureConfig(visible=True),
        signer_cn="Assinante Teste",
        chain_files=[cert_pem],
    )
    resp_val = server.handle_request(
        {
            "jsonrpc": "2.0",
            "id": 13,
            "method": "tools/call",
            "params": {"name": "pdf_validate_signature", "arguments": {"pdf_path": str(signed_pdf)}},
        }
    )
    assert resp_val is not None
    assert resp_val["result"]["isError"] is False
    val_data = json.loads(resp_val["result"]["content"][0]["text"])
    assert val_data["intact"] is True
    assert val_data["valid"] is True

    # 5. Bloqueio de caminho fora de --allowed-root
    resp_blocked = server.handle_request(
        {
            "jsonrpc": "2.0",
            "id": 14,
            "method": "tools/call",
            "params": {"name": "pdf_inspect", "arguments": {"pdf_path": str(outside_pdf)}},
        }
    )
    assert resp_blocked is not None
    assert resp_blocked["result"]["isError"] is True
    assert "allowed-root" in resp_blocked["result"]["content"][0]["text"]
