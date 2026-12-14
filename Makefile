.DEFAULT_GOAL := help

APP_NAME := SerproID PDF Signer
DMG_NAME := SerproID-PDF-Signer-macOS.dmg

.PHONY: help sync run test test-mode icon build dmg mcp clean

help: ## Mostra os comandos disponíveis
	@echo "$(APP_NAME) — Comandos do Makefile (macOS SwiftUI + Motor Python)"
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "  make %-12s %s\n", $$1, $$2}'

sync: ## Sincroniza ambiente Python com uv e compila o pacote SwiftUI
	uv sync --extra dev --extra build
	cd macos && swift build

run: ## Compila e abre o aplicativo nativo SwiftUI com SerproID real
	cd macos && swift build
	SERPROID_REPO_ROOT="$(CURDIR)" "$$(cd macos && swift build --show-bin-path)/SerproIDPDFSigner"

test-mode: ## Abre o aplicativo nativo SwiftUI em Modo de Teste (PDF exemplo + cert efêmero)
	cd macos && swift build
	SERPROID_REPO_ROOT="$(CURDIR)" "$$(cd macos && swift build --show-bin-path)/SerproIDPDFSigner" --test-mode

test: ## Executa a suíte Python (pytest) e verifica compilação SwiftUI
	uv run --extra dev pytest -v
	cd macos && swift build

icon: ## Gera o ícone macOS (icon.png e AppIcon.icns) via AppKit/CoreGraphics
	swift scripts/generate_icon.swift

build: icon ## Gera pacote Python (wheel/sdist) e o bundle nativo macOS (.app) em dist/
	uv build
	./scripts/build_macos_app.sh

dmg: build ## Empacota o SerproID PDF Signer.app em um instalador .dmg em dist/
	hdiutil create -volname "$(APP_NAME)" -srcfolder "dist/$(APP_NAME).app" -ov -format UDZO "dist/$(DMG_NAME)"
	@echo "DMG gerado em: dist/$(DMG_NAME)"

mcp: ## Inicia o servidor MCP JSON-RPC em stdio para agentes de IA
	uv run serproid-pdf-signer mcp

clean: ## Remove artefatos temporários de build e cache
	rm -rf build dist *.egg-info .pytest_cache src/*.egg-info macos/.build
