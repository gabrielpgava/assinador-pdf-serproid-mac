from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any, TextIO

from serproid_pdf_signer import __version__
from serproid_pdf_signer.metadata import APP_NAME, APP_SLUG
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
    validate_signed_pdf,
)

SUPPORTED_PROTOCOL_VERSION = "2024-11-05"


TOOL_DEFINITIONS: list[dict[str, Any]] = [
    {
        "name": "serproid_check_environment",
        "description": (
            "Verifica se o macOS tem o módulo PKCS#11 do SerproID Desktop (libneoidp11.dylib) "
            "e os certificados da cadeia ICP-Brasil disponíveis."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "lib_path": {
                    "type": "string",
                    "description": "Caminho opcional para libneoidp11.dylib.",
                }
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "serproid_list_certificates",
        "description": (
            "Lista os certificados digitais disponíveis no token PKCS#11 do SerproID Desktop "
            "(somente leitura, não dispara pedido de PIN no celular)."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "lib_path": {
                    "type": "string",
                    "description": "Caminho opcional para libneoidp11.dylib.",
                }
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "pdf_inspect",
        "description": (
            "Inspeciona um PDF: quantidade de páginas, dimensões em pontos (origem no canto "
            "inferior esquerdo), assinaturas existentes e coordenadas sugeridas para assinar."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "pdf_path": {"type": "string", "description": "Caminho do arquivo PDF."},
            },
            "required": ["pdf_path"],
            "additionalProperties": False,
        },
    },
    {
        "name": "pdf_render_page",
        "description": (
            "Renderiza uma página do PDF em PNG para inspeção visual. Se 'box' for informado, "
            "desenha a prévia do carimbo de assinatura (com logo opcional) SEM chamar o SerproID."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "pdf_path": {"type": "string", "description": "Caminho do PDF de entrada."},
                "output_png": {"type": "string", "description": "Caminho do PNG de saída."},
                "page": {
                    "oneOf": [{"type": "integer"}, {"type": "string"}],
                    "description": "Índice da página (0-based) ou 'last'. Padrão: 'last'.",
                },
                "scale": {
                    "type": "number",
                    "description": "Fator de escala da imagem (0.5 a 4.0). Padrão: 2.0.",
                },
                "box": {
                    "type": "array",
                    "items": {"type": "number"},
                    "minItems": 4,
                    "maxItems": 4,
                    "description": "Retângulo [x0, y0, x1, y1] em pontos PDF para prévia do carimbo.",
                },
                "signer_cn": {
                    "type": "string",
                    "description": "Nome exibido na prévia da assinatura.",
                },
                "extra_line": {
                    "type": "string",
                    "description": "Linha adicional exibida no carimbo.",
                },
                "logo_path": {
                    "type": "string",
                    "description": "Caminho opcional de logo PNG/JPG para incluir à esquerda.",
                },
                "show_border": {
                    "type": "boolean",
                    "description": "Se true, desenha borda ao redor do carimbo. Padrão: true.",
                },
            },
            "required": ["pdf_path", "output_png"],
            "additionalProperties": False,
        },
    },
    {
        "name": "pdf_preview_signature",
        "description": (
            "Gera um PDF de prévia com o carimbo visual posicionado (sem assinatura criptográfica "
            "e sem enviar pedido de PIN ao SerproID) para validar layout antes de assinar."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "input_path": {"type": "string", "description": "Caminho do PDF de entrada."},
                "output_path": {"type": "string", "description": "Caminho do PDF de prévia."},
                "page": {
                    "oneOf": [{"type": "integer"}, {"type": "string"}],
                    "description": "Página (0-based) ou 'last'. Padrão: 'last'.",
                },
                "box": {
                    "type": "array",
                    "items": {"type": "number"},
                    "minItems": 4,
                    "maxItems": 4,
                    "description": "Coordenadas [x0, y0, x1, y1] em pontos PDF.",
                },
                "logo_path": {"type": "string", "description": "Caminho opcional de logo PNG/JPG."},
                "signer_cn": {"type": "string", "description": "Nome exibido no carimbo."},
                "extra_line": {"type": "string", "description": "Linha adicional do carimbo."},
                "show_border": {"type": "boolean", "description": "Exibir borda (padrão: true)."},
            },
            "required": ["input_path", "output_path"],
            "additionalProperties": False,
        },
    },
    {
        "name": "pdf_sign_serproid",
        "description": (
            "Assina um PDF com o certificado em nuvem SerproID (PAdES-B / ICP-Brasil). "
            "ATENÇÃO: esta chamada envia uma notificação push de PIN para o aplicativo SerproID "
            "no celular do usuário, com janela de ~40 segundos para aprovação. Faça prévia com "
            "pdf_render_page/pdf_inspect e avise o usuário imediatamente antes de chamar."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "input_path": {"type": "string", "description": "Caminho do PDF de entrada."},
                "output_path": {"type": "string", "description": "Caminho do PDF assinado."},
                "cert_id_hex": {
                    "type": "string",
                    "description": "ID hexadecimal do certificado no SerproID (opcional).",
                },
                "visible": {
                    "type": "boolean",
                    "description": "Assinatura visível (padrão: true).",
                },
                "page": {
                    "oneOf": [{"type": "integer"}, {"type": "string"}],
                    "description": "Página (0-based) ou 'last'. Padrão: 'last'.",
                },
                "box": {
                    "type": "array",
                    "items": {"type": "number"},
                    "minItems": 4,
                    "maxItems": 4,
                    "description": "Retângulo [x0, y0, x1, y1] em pontos PDF.",
                },
                "logo_path": {"type": "string", "description": "Logo PNG/JPG opcional."},
                "reason": {"type": "string", "description": "Motivo da assinatura."},
                "location": {"type": "string", "description": "Local da assinatura."},
                "signer_display_name": {
                    "type": "string",
                    "description": "Nome customizado para exibição no carimbo.",
                },
                "extra_line": {"type": "string", "description": "Linha extra no carimbo."},
                "show_border": {"type": "boolean", "description": "Exibir borda (padrão: true)."},
                "embed_chain": {
                    "type": "boolean",
                    "description": "Embutir cadeia ICP-Brasil (padrão: true).",
                },
            },
            "required": ["input_path", "output_path"],
            "additionalProperties": False,
        },
    },
    {
        "name": "pdf_validate_signature",
        "description": (
            "Valida offline a assinatura digital mais recente de um PDF contra a cadeia ICP-Brasil."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "pdf_path": {"type": "string", "description": "Caminho do PDF assinado."},
            },
            "required": ["pdf_path"],
            "additionalProperties": False,
        },
    },
]


class McpServer:
    """Servidor MCP JSON-RPC 2.0 sobre stdio para integração com agentes de IA."""

    def __init__(self, allowed_roots: list[Path] | None = None) -> None:
        self.allowed_roots: list[Path] = [
            p.expanduser().resolve() for p in (allowed_roots or [])
        ]

    def _check_path(self, raw_path: str) -> Path:
        resolved = Path(raw_path).expanduser().resolve()
        if not self.allowed_roots:
            return resolved
        for root in self.allowed_roots:
            if resolved == root or root in resolved.parents:
                return resolved
        roots_str = ", ".join(str(r) for r in self.allowed_roots)
        raise SerproIDError(
            f"Caminho fora das pastas permitidas (--allowed-root): {resolved}. "
            f"Raízes permitidas: {roots_str}"
        )

    def _resolve_box_and_page(
        self,
        pdf_path: Path,
        page_arg: int | str | None,
        box_arg: list[float] | None,
    ) -> SignatureBox:
        inspection = inspect_pdf(pdf_path)
        if page_arg is None or (isinstance(page_arg, str) and page_arg.strip().lower() == "last"):
            page_idx = inspection.page_count - 1
        else:
            page_num = int(page_arg)
            page_idx = inspection.page_count + page_num if page_num < 0 else page_num
            page_idx = max(0, min(page_idx, inspection.page_count - 1))

        if box_arg is not None:
            if len(box_arg) != 4:
                raise ValueError("'box' deve conter exatamente 4 números [x0, y0, x1, y1].")
            x0, y0, x1, y1 = [float(v) for v in box_arg]
            return SignatureBox(page=page_idx, x0=x0, y0=y0, x1=x1, y1=y1)

        page_info = inspection.pages[page_idx]
        box_w = min(320.0, max(120.0, page_info.width_pt - 40.0))
        box_h = 66.0
        x0 = round((page_info.width_pt - box_w) / 2.0, 2)
        y0 = 90.0 if page_info.height_pt > 180.0 else max(10.0, (page_info.height_pt - box_h) / 2.0)
        return SignatureBox(page=page_idx, x0=x0, y0=y0, x1=x0 + box_w, y1=y0 + box_h)

    def call_tool(self, name: str, arguments: dict[str, Any] | None) -> dict[str, Any]:
        args = arguments or {}

        if name == "serproid_check_environment":
            return check_environment(args.get("lib_path"))

        if name == "serproid_list_certificates":
            certs = list_certificates(args.get("lib_path"))
            return {
                "count": len(certs),
                "certificates": [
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
                    for c in certs
                ],
            }

        if name == "pdf_inspect":
            pdf_path = self._check_path(args["pdf_path"])
            return inspect_pdf(pdf_path).to_dict()

        if name == "pdf_render_page":
            pdf_path = self._check_path(args["pdf_path"])
            output_png = self._check_path(args["output_png"])
            logo_path = str(self._check_path(args["logo_path"])) if args.get("logo_path") else None
            box = None
            if args.get("box") is not None:
                box = self._resolve_box_and_page(pdf_path, args.get("page", "last"), args["box"])
            rendered = render_pdf_page_png(
                pdf_path=pdf_path,
                output_png=output_png,
                page=args.get("page", "last"),
                scale=float(args.get("scale", 2.0)),
                preview_box=box,
                signer_cn=str(args.get("signer_cn") or "Assinante SerproID"),
                extra_line=str(args.get("extra_line") or "Certificado ICP-Brasil (SerproID)"),
                logo_path=logo_path,
                show_border=bool(args.get("show_border", True)),
            )
            return {"output_png": str(rendered), "ok": True}

        if name == "pdf_preview_signature":
            input_path = self._check_path(args["input_path"])
            output_path = self._check_path(args["output_path"])
            logo_path = str(self._check_path(args["logo_path"])) if args.get("logo_path") else None
            box = self._resolve_box_and_page(input_path, args.get("page", "last"), args.get("box"))
            cfg = SignatureConfig(
                visible=True,
                box=box,
                logo_path=logo_path,
                extra_line=str(args.get("extra_line") or "Certificado ICP-Brasil (SerproID)"),
                show_border=bool(args.get("show_border", True)),
            )
            out = create_preview_pdf(
                pdf_path=input_path,
                output_pdf=output_path,
                config=cfg,
                signer_cn=str(args.get("signer_cn") or "Assinante SerproID"),
            )
            return {
                "output_path": str(out),
                "page": box.page,
                "box": [box.x0, box.y0, box.x1, box.y1],
            }

        if name == "pdf_sign_serproid":
            input_path = self._check_path(args["input_path"])
            output_path = self._check_path(args["output_path"])
            logo_path = str(self._check_path(args["logo_path"])) if args.get("logo_path") else None
            visible = bool(args.get("visible", True))
            box = (
                self._resolve_box_and_page(input_path, args.get("page", "last"), args.get("box"))
                if visible
                else None
            )
            cfg = SignatureConfig(
                cert_id_hex=str(args.get("cert_id_hex") or ""),
                visible=visible,
                box=box,
                logo_path=logo_path,
                reason=str(args.get("reason") or "Assinatura digital ICP-Brasil (SerproID)"),
                location=str(args.get("location") or ""),
                signer_display_name=args.get("signer_display_name"),
                extra_line=str(args.get("extra_line") or "Certificado ICP-Brasil (SerproID)"),
                show_border=bool(args.get("show_border", True)),
                embed_chain=bool(args.get("embed_chain", True)),
            )
            res = sign_pdf_with_serproid(input_path=input_path, output_path=output_path, config=cfg)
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

        if name == "pdf_validate_signature":
            pdf_path = self._check_path(args["pdf_path"])
            summary = validate_signed_pdf(pdf_path)
            return {
                "pdf_path": str(pdf_path),
                "intact": summary.intact,
                "valid": summary.valid,
                "trusted": summary.trusted,
                "bottom_line": summary.bottom_line,
                "signer_cn": summary.signer_cn,
                "details": summary.details,
            }

        raise ValueError(f"Ferramenta desconhecida: {name}")

    def handle_request(self, req: dict[str, Any]) -> dict[str, Any] | None:
        method = req.get("method")
        req_id = req.get("id")
        params = req.get("params") or {}

        if method == "notifications/initialized":
            return None

        if req_id is None:
            return None

        if method == "initialize":
            client_version = params.get("protocolVersion") or SUPPORTED_PROTOCOL_VERSION
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "protocolVersion": client_version
                    if isinstance(client_version, str)
                    else SUPPORTED_PROTOCOL_VERSION,
                    "capabilities": {"tools": {"listChanged": False}},
                    "serverInfo": {
                        "name": APP_SLUG,
                        "title": APP_NAME,
                        "version": __version__,
                    },
                },
            }

        if method == "ping":
            return {"jsonrpc": "2.0", "id": req_id, "result": {}}

        if method == "tools/list":
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {"tools": TOOL_DEFINITIONS},
            }

        if method == "tools/call":
            tool_name = params.get("name", "")
            tool_args = params.get("arguments") or {}
            try:
                payload = self.call_tool(tool_name, tool_args)
                return {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "result": {
                        "content": [
                            {
                                "type": "text",
                                "text": json.dumps(payload, ensure_ascii=False, indent=2),
                            }
                        ],
                        "isError": False,
                    },
                }
            except Exception as exc:
                return {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "result": {
                        "content": [{"type": "text", "text": str(exc)}],
                        "isError": True,
                    },
                }

        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "error": {
                "code": -32601,
                "message": f"Method not found: {method}",
            },
        }


def run_mcp_stdio(
    allowed_roots: list[Path] | None = None,
    stdin: TextIO | None = None,
    stdout: TextIO | None = None,
) -> int:
    """Executa o servidor MCP em stdio (JSON-RPC por linha)."""
    in_stream = stdin or sys.stdin
    out_stream = stdout or sys.stdout
    server = McpServer(allowed_roots=allowed_roots)

    for raw_line in in_stream:
        line = raw_line.strip()
        if not line:
            continue
        try:
            req = json.loads(line)
        except json.JSONDecodeError as exc:
            err_resp = {
                "jsonrpc": "2.0",
                "id": None,
                "error": {"code": -32700, "message": f"Parse error: {exc}"},
            }
            out_stream.write(json.dumps(err_resp, ensure_ascii=False) + "\n")
            out_stream.flush()
            continue

        resp = server.handle_request(req)
        if resp is not None:
            out_stream.write(json.dumps(resp, ensure_ascii=False) + "\n")
            out_stream.flush()

    return 0
