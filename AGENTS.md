# AGENTS.md — Assinador PDF SerproID (macOS)

Instruções operacionais do projeto para agentes e desenvolvedores. Leia este arquivo antes de editar código, compilar ou publicar releases.

---

## 1. Arquitetura e regras do projeto

- **Frontend nativo macOS:** [`macos/`](macos/) — aplicativo em **SwiftUI + Apple PDFKit** (`AssinadorPDFSerproID`) e módulo de atualização [`UpdateKit`](macos/Sources/UpdateKit/UpdateKit.swift).
- **Motor de assinatura e IA:** [`src/serproid_pdf_signer/`](src/serproid_pdf_signer/) — motor Python (`pyHanko` + `python-pkcs11`) para `libneoidp11.dylib`, CLI JSON (`assinador-pdf-serproid`) e servidor MCP stdio.
- **Regras obrigatórias:**
  1. Preservar o motor Python PKCS#11/PAdES-B e a interface nativa SwiftUI (não reintroduzir Qt/PySide6).
  2. Manter a licença **PolyForm Shield License 1.0.0** ([`LICENSE`](LICENSE)) e o crédito **Ideal Opposite** (`https://idealopposite.com`) na janela **Sobre**, `Info.plist` e `README.md` — **não** adicionar rodapé abaixo do botão de assinatura.
  3. **Não** criar `.github/workflows/` (builds e releases são feitos localmente em macOS).
  4. **Privacidade (repositório público):** nunca commitar CNPJ, CPF, e-mails privados, certificados/chaves (`.cer`, `.p12`, `.p8`, `.pem`), credenciais ou PDFs pessoais.

---

## 2. Passo a passo obrigatório para novos releases (macOS + GitHub `releases/latest`)

O aplicativo verifica atualizações automaticamente via `https://api.github.com/repos/gabrielpgava/assinador-pdf-serproid-mac/releases/latest` e espera um `.zip` assinado anexado ao release. Siga exatamente estes passos em toda nova versão:

### Passo 1 — Sincronizar a versão
Atualize a nova versão SemVer (ex.: `0.2.0`) nos **três** pontos abaixo para manter `Info.plist`, Python CLI/MCP e `UpdateKit` alinhados:
1. [`pyproject.toml`](pyproject.toml) → `version = "X.Y.Z"`
2. [`src/serproid_pdf_signer/__init__.py`](src/serproid_pdf_signer/__init__.py) → `__version__ = "X.Y.Z"`
3. [`macos/Sources/AssinadorPDFSerproID/Models.swift`](macos/Sources/AssinadorPDFSerproID/Models.swift) → `AppMetadata.version = "X.Y.Z"`

### Passo 2 — Rodar toda a suíte de testes
```bash
make test
```
Confirme **0 falhas e 0 warnings** no `pytest`, no `swift test` (`UpdateKitTests`) e no `swift build`.

### Passo 3 — Verificar o certificado Apple `Developer ID Application`
```bash
security find-identity -v -p codesigning | grep "Developer ID Application"
```
Certifique-se de que uma identidade válida `Developer ID Application: ...` está instalada no Keychain do Mac antes de empacotar o release.

### Passo 4 — Compilar e assinar o `.app` e o `.zip` com Hardened Runtime
```bash
REQUIRE_DEVELOPER_ID=1 make zip
```
*(Alternativa equivalente: `make release-zip`.)*

Este comando executa [`scripts/build_macos_app.sh`](scripts/build_macos_app.sh), assina bottom-up todas as bibliotecas/binários com `--options runtime --timestamp` e os entitlements de [`scripts/entitlements.plist`](scripts/entitlements.plist) (necessários para o motor Python carregar `libneoidp11.dylib` do SerproID), gera `dist/Assinador PDF SerproID.app` e empacota `dist/Assinador-PDF-SerproID-vX.Y.Z-macOS.zip`.

*(Opcional, quando houver um perfil `xcrun notarytool` configurado no Keychain)*:
```bash
NOTARY_PROFILE="<nome-do-perfil>" make notarize
```
Envia o `.zip` para notarização da Apple, aplica `xcrun stapler staple` no `.app` e regera `dist/Assinador-PDF-SerproID-vX.Y.Z-macOS.zip`.

### Passo 5 — Validar assinatura, Hardened Runtime e motor PKCS#11 embutido
```bash
codesign --verify --deep --strict --verbose=2 "dist/Assinador PDF SerproID.app"
codesign -dvv "dist/Assinador PDF SerproID.app" 2>&1 | grep -E "Authority=|Timestamp=|Runtime"
"dist/Assinador PDF SerproID.app/Contents/Resources/serproid-engine/serproid-engine" certs --json
```
Confirme:
- `codesign --verify` termina sem erros;
- `Authority=` exibe `Developer ID Application: ...` com `Timestamp=`;
- o motor embutido executa sob Hardened Runtime e retorna JSON limpo (`"ready": true` quando o SerproID Desktop estiver instalado) sem warnings no `stderr`.

### Passo 6 — Auditoria de privacidade e Git limpo
```bash
git status
```
Garanta que `dist/`, `build/`, `.venv/`, `macos/.build/`, certificados locais ou PDFs de teste não estão incluídos no commit.

### Passo 7 — Commit e push para `main`
```bash
git add -A
git commit -m "Release vX.Y.Z"
git push origin main
```

### Passo 8 — Publicar o release no GitHub anexando o `.zip`
```bash
gh release create "vX.Y.Z" "dist/Assinador-PDF-SerproID-vX.Y.Z-macOS.zip" \
  --title "Assinador PDF SerproID vX.Y.Z" \
  --notes "Resumo em português das novidades e correções desta versão."
```
*(O anexo `.zip` é obrigatório para o auto-update baixar, substituir o `.app` e reiniciar automaticamente.)*

### Passo 9 — Validar o endpoint do auto-update
```bash
gh api repos/gabrielpgava/assinador-pdf-serproid-mac/releases/latest --jq '{tag_name, assets: [.assets[] | {name, size}]}'
```
Confirme que `tag_name` corresponde a `vX.Y.Z` e que `Assinador-PDF-SerproID-vX.Y.Z-macOS.zip` aparece listado em `assets`.
