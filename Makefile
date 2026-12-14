.DEFAULT_GOAL := help

APP_NAME := SerproID PDF Signer
DMG_NAME := SerproID-PDF-Signer-macOS.dmg

.PHONY: help sync run test test-mode icon build dmg mcp clean

help: ## Mostra os comandos disponíveis
	@echo "$(APP_NAME) — Comandos do Makefile (macOS)"
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "  make %-12s %s\n", $$1, $$2}'

sync: ## Sincroniza ambiente e dependências com uv
	uv sync --extra dev --extra build

run: ## Executa o aplicativo macOS com certificado SerproID real
	uv run serproid-pdf-signer

test-mode: ## Abre o aplicativo em Modo de Teste (PDF exemplo + certificado efêmero)
	uv run serproid-pdf-signer --test-mode

test: ## Executa a suíte de testes automatizados (pytest)
	uv run --extra dev pytest -v

icon: ## Gera o ícone macOS (icon.png e AppIcon.icns)
	QT_QPA_PLATFORM=offscreen uv run python scripts/generate_icon.py

build: icon ## Gera pacote Python (wheel/sdist) e bundle macOS (.app) em dist/
	uv build
	./scripts/build_macos_app.sh

dmg: build ## Empacota o SerproID PDF Signer.app em um instalador .dmg em dist/
	hdiutil create -volname "$(APP_NAME)" -srcfolder "dist/$(APP_NAME).app" -ov -format UDZO "dist/$(DMG_NAME)"
	@echo "DMG gerado em: dist/$(DMG_NAME)"

mcp: ## Inicia o servidor MCP JSON-RPC em stdio para agentes de IA
	uv run serproid-pdf-signer mcp

clean: ## Remove artefatos temporários de build e cache
	rm -rf build dist *.egg-info .pytest_cache src/*.egg-info
