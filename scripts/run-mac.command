#!/bin/bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
REPO_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
cd "$REPO_DIR"

if command -v uv >/dev/null 2>&1; then
    exec uv run assinador-pdf-serproid "$@"
elif [ -x ".venv/bin/assinador-pdf-serproid" ]; then
    exec ".venv/bin/assinador-pdf-serproid" "$@"
elif command -v python3 >/dev/null 2>&1; then
    exec python3 -m serproid_pdf_signer.cli "$@"
else
    echo "Erro: instale 'uv' (https://docs.astral.sh/uv/) ou Python 3.11+." >&2
    exit 1
fi
