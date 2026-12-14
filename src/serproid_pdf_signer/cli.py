from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

from serproid_pdf_signer import __version__
from serproid_pdf_signer.mcp_server import run_mcp_stdio
from serproid_pdf_signer.metadata import APP_NAME, APP_SLUG, DEVELOPER_NAME, DEVELOPER_URL
from serproid_pdf_signer.pdf_tools import (
    check_environment,
    create_preview_pdf,
    inspect_pdf,
    render_pdf_page_png,
)
from serproid_pdf_signer.serproid import SerproIDError, list_certificates
from serproid_pdf_signer.signer import (
    SignatureBox,
    SignatureConfig,
    sign_pdf_with_serproid,
    sign_pdf_with_signer,
    validate_signed_pdf,
)
from serproid_pdf_signer.test_mode import create_ephemeral_test_identity, create_sample_pdf

SUBCOMMANDS = {
    "gui",
    "mcp",
    "certs",
    "inspect",
    "preview",
    "sign",
    "validate",
    "test-sample",
    "test-sign",
}


def _parse_box(raw: str | None, page: int, page_w: float, page_h: float) -> SignatureBox:
    if raw:
        parts = [float(x.strip()) for x in raw.split(",")]
        if len(parts) != 4:
            raise ValueError("--box deve ter 4 valores separados por vírgula: x0,y0,x1,y1")
        return SignatureBox(page=page, x0=parts[0], y0=parts[1], x1=parts[2], y1=parts[3])
    box_w = min(320.0, max(120.0, page_w - 40.0))
    box_h = 66.0
    x0 = round((page_w - box_w) / 2.0, 2)
    y0 = 90.0 if page_h > 180.0 else max(10.0, (page_h - box_h) / 2.0)
    return SignatureBox(page=page, x0=x0, y0=y0, x1=x0 + box_w, y1=y0 + box_h)


def _resolve_page(raw: str, page_count: int) -> int:
    if raw.strip().lower() == "last":
        return page_count - 1
    num = int(raw)
    idx = page_count + num if num < 0 else num
    return max(0, min(idx, page_count - 1))


def _print_output(data: Any, as_json: bool) -> None:
    if as_json:
        print(json.dumps(data, ensure_ascii=False, indent=2))
        return
    if isinstance(data, dict):
        for k, v in data.items():
            print(f"{k}: {v}")
    else:
        print(data)


def _launch_native_gui(initial_pdf: str | None = None, *, test_mode: bool = False) -> int:
    """Abre a interface nativa macOS em SwiftUI (Assinador PDF SerproID)."""
    repo_root = Path(__file__).resolve().parent.parent.parent
    candidates = [
        repo_root / "dist" / f"{APP_NAME}.app" / "Contents" / "MacOS" / APP_NAME,
        Path(f"/Applications/{APP_NAME}.app/Contents/MacOS/{APP_NAME}"),
        repo_root / "macos" / ".build" / "release" / "AssinadorPDFSerproID",
        repo_root / "macos" / ".build" / "debug" / "AssinadorPDFSerproID",
    ]
    exe = next((p for p in candidates if p.is_file()), None)
    if exe is None:
        print(
            f"Interface nativa SwiftUI não compilada ainda. "
            f"Execute 'make run' (ou 'make build') na pasta {repo_root}.",
            file=sys.stderr,
        )
        return 1

    cmd = [str(exe)]
    if test_mode:
        cmd.append("--test-mode")
    if initial_pdf:
        cmd.append(str(Path(initial_pdf).expanduser().resolve()))

    subprocess.Popen(cmd, start_new_session=True)
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog=APP_SLUG,
        description=(
            f"{APP_NAME} — Motor PKCS#11 / PAdES-B, CLI JSON, servidor MCP e launcher SwiftUI para macOS. "
            f"Desenvolvido por {DEVELOPER_NAME} ({DEVELOPER_URL})."
        ),
    )
    parser.add_argument("--version", action="version", version=f"{APP_NAME} {__version__}")
    parser.add_argument(
        "--test-mode",
        action="store_true",
        help="Abre a interface nativa em Modo de Teste (PDF e certificado local efêmero, sem SerproID).",
    )
    sub = parser.add_subparsers(dest="command")

    # gui
    p_gui = sub.add_parser("gui", help=f"Abre a interface nativa SwiftUI do {APP_NAME}.")
    p_gui.add_argument("pdf", nargs="?", help="PDF opcional para abrir imediatamente.")
    p_gui.add_argument(
        "--test-mode",
        action="store_true",
        help="Inicia em Modo de Teste com PDF de exemplo e certificado efêmero local.",
    )

    # mcp
    p_mcp = sub.add_parser("mcp", help=f"Inicia o servidor MCP JSON-RPC em stdio do {APP_NAME}.")
    p_mcp.add_argument(
        "--allowed-root",
        action="append",
        default=[],
        help="Pasta permitida para leitura/gravação de arquivos (pode repetir).",
    )

    # certs
    p_certs = sub.add_parser("certs", help="Lista certificados no SerproID e status do ambiente.")
    p_certs.add_argument("--json", action="store_true", help="Saída estruturada em JSON.")

    # inspect
    p_inspect = sub.add_parser("inspect", help="Inspeciona páginas e assinaturas de um PDF.")
    p_inspect.add_argument("pdf", help="Caminho do PDF.")
    p_inspect.add_argument("--json", action="store_true", help="Saída estruturada em JSON.")

    # preview
    p_prev = sub.add_parser("preview", help="Gera prévia PNG ou PDF do carimbo sem chamar o SerproID.")
    p_prev.add_argument("pdf", help="PDF de entrada.")
    p_prev.add_argument("--out", required=True, help="Arquivo de saída (.png ou .pdf).")
    p_prev.add_argument("--page", default="last", help="Página 0-based ou 'last' (padrão: last).")
    p_prev.add_argument("--box", help="Coordenadas PDF x0,y0,x1,y1.")
    p_prev.add_argument("--logo", help="Caminho opcional de logo PNG/JPG.")
    p_prev.add_argument("--signer-name", default="Assinante SerproID", help="Nome exibido.")
    p_prev.add_argument("--extra-line", default="Certificado ICP-Brasil (SerproID)", help="Linha extra.")
    p_prev.add_argument("--no-border", action="store_true", help="Oculta a borda do carimbo.")
    p_prev.add_argument("--scale", type=float, default=2.0, help="Escala PNG (padrão: 2.0).")
    p_prev.add_argument("--json", action="store_true", help="Saída estruturada em JSON.")

    # sign
    p_sign = sub.add_parser("sign", help="Assina um PDF via SerproID (envia PIN ao celular).")
    p_sign.add_argument("pdf", help="PDF de entrada.")
    p_sign.add_argument("-o", "--output", help="PDF de saída (padrão: <nome>_assinado.pdf).")
    p_sign.add_argument("--page", default="last", help="Página 0-based ou 'last' (padrão: last).")
    p_sign.add_argument("--box", help="Coordenadas PDF x0,y0,x1,y1.")
    p_sign.add_argument("--invisible", action="store_true", help="Cria assinatura invisível.")
    p_sign.add_argument("--logo", help="Caminho opcional de logo PNG/JPG.")
    p_sign.add_argument("--reason", default="Assinatura digital ICP-Brasil (SerproID)", help="Motivo.")
    p_sign.add_argument("--location", default="", help="Local.")
    p_sign.add_argument("--signer-name", help="Nome de exibição customizado.")
    p_sign.add_argument("--extra-line", default="Certificado ICP-Brasil (SerproID)", help="Linha extra.")
    p_sign.add_argument("--no-border", action="store_true", help="Oculta borda do carimbo.")
    p_sign.add_argument("--cert-id", default="", help="ID hexadecimal do certificado.")
    p_sign.add_argument("--no-chain", action="store_true", help="Não embutir cadeia ICP-Brasil.")
    p_sign.add_argument("--json", action="store_true", help="Saída estruturada em JSON.")

    # test-sample
    p_tsample = sub.add_parser("test-sample", help="Gera PDF de demonstração para o Modo de Teste.")
    p_tsample.add_argument("--out", required=True, help="Caminho do PDF de exemplo.")
    p_tsample.add_argument("--json", action="store_true", help="Saída estruturada em JSON.")

    # test-sign
    p_tsign = sub.add_parser("test-sign", help="Assina um PDF com certificado RSA efêmero local (Modo de Teste).")
    p_tsign.add_argument("pdf", help="PDF de entrada.")
    p_tsign.add_argument("-o", "--output", help="PDF de saída (padrão: <nome>_assinado.pdf).")
    p_tsign.add_argument("--page", default="last", help="Página 0-based ou 'last' (padrão: last).")
    p_tsign.add_argument("--box", help="Coordenadas PDF x0,y0,x1,y1.")
    p_tsign.add_argument("--invisible", action="store_true", help="Cria assinatura invisível.")
    p_tsign.add_argument("--logo", help="Caminho opcional de logo PNG/JPG.")
    p_tsign.add_argument("--reason", default="Assinatura digital ICP-Brasil (SerproID)", help="Motivo.")
    p_tsign.add_argument("--location", default="", help="Local.")
    p_tsign.add_argument("--signer-name", help="Nome de exibição customizado.")
    p_tsign.add_argument("--extra-line", default="Certificado ICP-Brasil (SerproID)", help="Linha extra.")
    p_tsign.add_argument("--no-border", action="store_true", help="Oculta borda do carimbo.")
    p_tsign.add_argument("--json", action="store_true", help="Saída estruturada em JSON.")

    # validate
    p_val = sub.add_parser("validate", help="Valida offline a assinatura de um PDF.")
    p_val.add_argument("pdf", help="Caminho do PDF assinado.")
    p_val.add_argument("--json", action="store_true", help="Saída estruturada em JSON.")

    return parser


def _sign_result_payload(res) -> dict[str, Any]:
    return {
        "output_path": str(res.output_path),
        "field_name": res.field_name,
        "signer_cn": res.signer_cn,
        "validation": {
            "intact": res.validation.intact,
            "valid": res.validation.valid,
            "trusted": res.validation.trusted,
            "bottom_line": res.validation.bottom_line,
        }
        if res.validation
        else None,
    }


def main(argv: list[str] | None = None) -> int:
    raw_args = list(sys.argv[1:] if argv is None else argv)

    if not raw_args:
        return _launch_native_gui()
    if raw_args == ["--test-mode"]:
        return _launch_native_gui(test_mode=True)
    if not raw_args[0].startswith("-") and raw_args[0] not in SUBCOMMANDS:
        test_mode = "--test-mode" in raw_args[1:]
        return _launch_native_gui(initial_pdf=raw_args[0], test_mode=test_mode)

    parser = build_parser()
    args = parser.parse_args(raw_args)

    if args.command is None:
        return _launch_native_gui(test_mode=bool(args.test_mode))

    try:
        if args.command == "gui":
            return _launch_native_gui(initial_pdf=args.pdf, test_mode=bool(args.test_mode))

        if args.command == "mcp":
            roots = [Path(r) for r in args.allowed_root] if args.allowed_root else None
            return run_mcp_stdio(allowed_roots=roots)

        if args.command == "certs":
            env = check_environment()
            certs = []
            error = None
            if env["ready"]:
                try:
                    certs = [
                        {
                            "label": c.label,
                            "common_name": c.common_name,
                            "issuer_cn": c.issuer_cn,
                            "cert_id_hex": c.cert_id_hex,
                            "serial_hex": c.serial_hex,
                            "not_before": c.not_before.isoformat(),
                            "not_after": c.not_after.isoformat(),
                            "has_private_key": c.has_private_key,
                        }
                        for c in list_certificates()
                    ]
                except SerproIDError as exc:
                    error = str(exc)
            payload = {"environment": env, "certificates": certs, "error": error}
            if args.json:
                print(json.dumps(payload, ensure_ascii=False, indent=2))
            else:
                print(f"Biblioteca PKCS#11: {env['pkcs11_library'] or 'não encontrada'}")
                print(f"Certificados ICP-Brasil na cadeia: {env['icp_brasil_chain_count']}")
                for c in certs:
                    print(f"- {c['common_name']} (ID={c['cert_id_hex']}, válido até {c['not_after']})")
                if error:
                    print(f"Aviso: {error}", file=sys.stderr)
            return 0

        if args.command == "inspect":
            data = inspect_pdf(args.pdf).to_dict()
            _print_output(data, args.json)
            return 0

        if args.command == "preview":
            inspection = inspect_pdf(args.pdf)
            page_idx = _resolve_page(args.page, inspection.page_count)
            pinfo = inspection.pages[page_idx]
            box = _parse_box(args.box, page_idx, pinfo.width_pt, pinfo.height_pt)
            out_path = Path(args.out).expanduser().resolve()
            if out_path.suffix.lower() == ".png":
                rendered = render_pdf_page_png(
                    pdf_path=args.pdf,
                    output_png=out_path,
                    page=page_idx,
                    scale=args.scale,
                    preview_box=box,
                    signer_cn=args.signer_name,
                    extra_line=args.extra_line,
                    logo_path=args.logo,
                    show_border=not args.no_border,
                )
                payload = {
                    "output_png": str(rendered),
                    "page": page_idx,
                    "box": [box.x0, box.y0, box.x1, box.y1],
                }
            else:
                cfg = SignatureConfig(
                    visible=True,
                    box=box,
                    logo_path=args.logo,
                    extra_line=args.extra_line,
                    show_border=not args.no_border,
                )
                created = create_preview_pdf(args.pdf, out_path, cfg, signer_cn=args.signer_name)
                payload = {
                    "output_pdf": str(created),
                    "page": page_idx,
                    "box": [box.x0, box.y0, box.x1, box.y1],
                }
            _print_output(payload, args.json)
            return 0

        if args.command == "sign":
            src = Path(args.pdf).expanduser().resolve()
            out = (
                Path(args.output).expanduser().resolve()
                if args.output
                else src.with_name(f"{src.stem}_assinado.pdf")
            )
            visible = not args.invisible
            box = None
            if visible:
                inspection = inspect_pdf(src)
                page_idx = _resolve_page(args.page, inspection.page_count)
                pinfo = inspection.pages[page_idx]
                box = _parse_box(args.box, page_idx, pinfo.width_pt, pinfo.height_pt)

            cfg = SignatureConfig(
                cert_id_hex=args.cert_id,
                visible=visible,
                box=box,
                logo_path=args.logo,
                reason=args.reason,
                location=args.location,
                signer_display_name=args.signer_name,
                extra_line=args.extra_line,
                show_border=not args.no_border,
                embed_chain=not args.no_chain,
            )

            def _progress(msg: str) -> None:
                if not args.json:
                    print(msg, file=sys.stderr, flush=True)

            res = sign_pdf_with_serproid(src, out, cfg, progress_callback=_progress)
            _print_output(_sign_result_payload(res), args.json)
            return 0

        if args.command == "test-sample":
            out = create_sample_pdf(Path(args.out).expanduser().resolve())
            _print_output({"sample_pdf": str(out)}, args.json)
            return 0

        if args.command == "test-sign":
            src = Path(args.pdf).expanduser().resolve()
            out = (
                Path(args.output).expanduser().resolve()
                if args.output
                else src.with_name(f"{src.stem}_assinado.pdf")
            )
            visible = not args.invisible
            box = None
            if visible:
                inspection = inspect_pdf(src)
                page_idx = _resolve_page(args.page, inspection.page_count)
                pinfo = inspection.pages[page_idx]
                box = _parse_box(args.box, page_idx, pinfo.width_pt, pinfo.height_pt)

            cfg = SignatureConfig(
                visible=visible,
                box=box,
                logo_path=args.logo,
                reason=args.reason,
                location=args.location,
                signer_display_name=args.signer_name,
                extra_line=args.extra_line,
                show_border=not args.no_border,
                embed_chain=False,
            )
            with tempfile.TemporaryDirectory(prefix="serproid-test-sign-") as td:
                signer, cert_pem, _, default_cn = create_ephemeral_test_identity(Path(td))
                res = sign_pdf_with_signer(
                    input_path=src,
                    output_path=out,
                    pdf_signer_obj=signer,
                    config=cfg,
                    signer_cn=args.signer_name or default_cn,
                    chain_files=[cert_pem],
                )
            _print_output(_sign_result_payload(res), args.json)
            return 0

        if args.command == "validate":
            summary = validate_signed_pdf(args.pdf)
            payload = {
                "pdf_path": str(Path(args.pdf).expanduser().resolve()),
                "intact": summary.intact,
                "valid": summary.valid,
                "trusted": summary.trusted,
                "bottom_line": summary.bottom_line,
                "signer_cn": summary.signer_cn,
                "details": summary.details,
            }
            _print_output(payload, args.json)
            return 0 if summary.intact and summary.valid else 2

    except Exception as exc:
        if getattr(args, "json", False):
            print(json.dumps({"error": str(exc)}, ensure_ascii=False))
        else:
            print(f"Erro: {exc}", file=sys.stderr)
        return 1

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
