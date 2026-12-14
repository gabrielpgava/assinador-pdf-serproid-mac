.DEFAULT_GOAL := help

APP_NAME := Assinador PDF SerproID
APP_VERSION := $(shell python3 -c 'import tomllib; print(tomllib.load(open("pyproject.toml","rb"))["project"]["version"])')
DMG_NAME := Assinador-PDF-SerproID-macOS.dmg
ZIP_NAME := Assinador-PDF-SerproID-v$(APP_VERSION)-macOS.zip

.PHONY: help sync run test test-mode icon build dmg zip mcp clean

help: ## Mostra os comandos disponíveis
	@echo "$(APP_NAME) — Comandos do Makefile (macOS SwiftUI + Motor Python)"
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "  make %-12s %s\n", $$1, $$2}'

sync: ## Sincroniza ambiente Python com uv e compila o pacote SwiftUI
	uv sync --extra dev --extra build
	cd macos && swift build

run: ## Compila e abre o aplicativo nativo SwiftUI com SerproID real
	cd macos && swift build
	SERPROID_REPO_ROOT="$(CURDIR)" "$$(cd macos && swift build --show-bin-path)/AssinadorPDFSerproID"

test-mode: ## Abre o aplicativo nativo SwiftUI em Modo de Teste (PDF exemplo + cert efêmero)
	cd macos && swift build
	SERPROID_REPO_ROOT="$(CURDIR)" "$$(cd macos && swift build --show-bin-path)/AssinadorPDFSerproID" --test-mode

test: ## Executa a suíte Python (pytest), testes Swift (swift test) e build SwiftUI
	uv run --extra dev pytest -v
	cd macos && swift test
	cd macos && swift build

icon: ## Gera o ícone macOS (icon.png e AppIcon.icns) via AppKit/CoreGraphics
	swift scripts/generate_icon.swift

build: icon ## Gera pacote Python (wheel/sdist) e o bundle nativo macOS (.app) em dist/
	uv build
	./scripts/build_macos_app.sh

zip: build ## Empacota o .app em .zip pronto para GitHub Releases (usado pelo auto-update)
	rm -f "dist/$(ZIP_NAME)"
	ditto -c -k --sequesterRsrc --keepParent "dist/$(APP_NAME).app" "dist/$(ZIP_NAME)"
	@echo "ZIP de release gerado em: dist/$(ZIP_NAME)"

dmg: build ## Empacota o Assinador PDF SerproID.app em um instalador .dmg em dist/
	hdiutil create -volname "$(APP_NAME)" -srcfolder "dist/$(APP_NAME).app" -ov -format UDZO "dist/$(DMG_NAME)"
	@echo "DMG gerado em: dist/$(DMG_NAME)"

mcp: ## Inicia o servidor MCP JSON-RPC em stdio para agentes de IA
	uv run assinador-pdf-serproid mcp

clean: ## Remove artefatos temporários de build e cache
	rm -rf build dist *.egg-info .pytest_cache src/*.egg-info macos/.build
