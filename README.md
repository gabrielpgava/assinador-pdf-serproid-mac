# SerproID PDF Signer (macOS)

Aplicativo nativo macOS em **SwiftUI + PDFKit** alimentado pelo motor criptográfico em Python (`pyHanko` + `python-pkcs11`), além de CLI estruturada (`--json`) e servidor **MCP (Model Context Protocol)** para assinar documentos PDF com certificado digital em nuvem **SerproID** (ICP-Brasil / e-CPF / e-CNPJ).

Desenvolvido por **[Ideal Opposite](https://idealopposite.com)**.

> **Por que o SerproID PDF Signer existe?**
> No macOS, o **SerproID Desktop** não instala o certificado no Keychain nem registra um driver CryptoTokenKit — ele expõe o token exclusivamente pela biblioteca PKCS#11 `libneoidp11.dylib`. Por isso, aplicativos que leem apenas o Keychain do macOS não enxergam o certificado SerproID. O **SerproID PDF Signer** conversa diretamente com a `libneoidp11.dylib` e gera assinaturas **PAdES-B (`ETSI.CAdES.detached`)** com a cadeia ICP-Brasil embutida.

---

## Arquitetura

- **Interface macOS 100% nativa (SwiftUI + Apple `PDFKit`):** localizada em [`macos/`](macos/), entrega fluidez, zoom/rolagem nativos, menus Apple HIG, inspetor responsivo e diálogo **Sobre** nativo sem dependências pesadas de UI.
- **Motor PKCS#11 / PAdES-B em Python:** localizado em [`src/serproid_pdf_signer/`](src/serproid_pdf_signer/), responsável pela comunicação com `libneoidp11.dylib`, cadeia ICP-Brasil, carimbo visual com logo, validação offline, CLI `--json` e servidor MCP.

---

## Principais recursos

- **Focado em macOS (macOS 14+, Apple Silicon & Intel):** descoberta automática da `libneoidp11.dylib` em `/Applications/SerproID Desktop.app` (ou `NeoID Desktop.app`) e carregamento automático das cadeias ICP-Brasil instaladas junto ao app.
- **Posicionamento visual nativo (`PDFKit`):**
  - Tela inicial com *drag & drop* para abrir PDFs.
  - Quadro de assinatura **arrastável e redimensionável pelos 4 cantos** diretamente sobre qualquer página, além de atalhos rápidos (`Inf. Centro`, `Inf. Direita`, `Centro`) e ajuste fino `X / Y / Largura / Altura`.
  - Suporte opcional a **logo personalizado (PNG/JPG com transparência)** com miniatura, texto adicional, motivo, local e borda configurável.
  - Assinatura em background com contador regressivo de **40 segundos** (tempo limite da aprovação por push/PIN no celular) e atalhos pós-assinatura para abrir no **Finder** ou no **Preview**.
- **Modo de Teste integrado (`--test-mode` / `make test-mode`):** gera um PDF de demonstração de 2 páginas e um certificado RSA-2048 efêmero local para testar posicionamento, logo e fluxo completo de assinatura instantaneamente, sem precisar acionar o celular.
- **Pronto para Agentes de IA (MCP + CLI JSON + Skill):**
  - Servidor **MCP nativo via `stdio`** (sem dependências extras) com 7 ferramentas: inspeção de PDF, renderização de prévia visual em PNG/PDF *sem* disparar pedido de PIN, assinatura SerproID e validação offline.
  - CLI completa com saída `--json` e guia de uso em [`skills/serproid-pdf-signer/SKILL.md`](skills/serproid-pdf-signer/SKILL.md).
- **Segurança em drives na nuvem:** grava em arquivo temporário local, valida criptograficamente a assinatura e só então copia para o destino (evita corrupção em iCloud Drive, Google Drive ou montagens FUSE).

---

## Pré-requisitos (macOS)

1. **macOS 14+** (Apple Silicon ou Intel) com [**SerproID Desktop**](https://servicos.serpro.gov.br/serproid/) instalado em `/Applications` e pareado com seu celular (opcional para `make test-mode`).
2. [**uv**](https://docs.astral.sh/uv/) (Python 3.11+) e **Xcode Command Line Tools / Xcode** (`swift`).

> **Nota sobre o PIN no celular:** ao assinar com o SerproID real, a biblioteca `libneoidp11.dylib` envia uma notificação para o aplicativo **SerproID** no seu telefone e aguarda cerca de **40 segundos** pela confirmação do PIN. Deixe o celular por perto antes de clicar em **Assinar PDF com SerproID**.

---

## Como executar e compilar (Makefile)

```bash
git clone https://github.com/gabrielpgava/serproid-pdf-signer-mac.git
cd serproid-pdf-signer-mac
```

Comandos prontos via `make`:

| Comando | O que faz |
| --- | --- |
| `make run` | Compila e abre o **SerproID PDF Signer** (SwiftUI) com seu certificado SerproID real |
| `make test-mode` | Abre o app SwiftUI em **Modo de Teste** (PDF exemplo + certificado efêmero local) |
| `make test` | Executa testes Python (`pytest`) e compila o pacote SwiftUI (`swift build`) |
| `make icon` | Gera `icon.png` (1024×1024) e `AppIcon.icns` via AppKit/CoreGraphics |
| `make build` | Gera `dist/SerproID PDF Signer.app` (binário SwiftUI + helper Python empacotado) |
| `make dmg` | Empacota o `.app` em `dist/SerproID-PDF-Signer-macOS.dmg` |
| `make mcp` | Inicia o servidor MCP em `stdio` para agentes de IA |
| `make clean` | Limpa pastas `build/`, `dist/`, `macos/.build` e caches |

---

## Linha de comando (CLI)

Listar certificados detectados no SerproID:

```bash
uv run serproid-pdf-signer certs --json
```

Inspecionar páginas e sugerir coordenadas (`[x0, y0, x1, y1]` em pontos PDF, origem no canto inferior esquerdo):

```bash
uv run serproid-pdf-signer inspect documento.pdf --json
```

Gerar prévia visual em PNG **sem chamar o SerproID**:

```bash
uv run serproid-pdf-signer preview documento.pdf \
  --out /tmp/previa.png \
  --page last \
  --box 137,90,457,156 \
  --logo /caminho/logo.png \
  --json
```

Assinar o documento e validar offline:

```bash
uv run serproid-pdf-signer sign documento.pdf \
  -o documento_assinado.pdf \
  --page last \
  --box 137,90,457,156 \
  --logo /caminho/logo.png \
  --reason "Assinatura digital de documento" \
  --location "Cidade - UF" \
  --json
```

Validar um PDF já assinado contra a cadeia ICP-Brasil:

```bash
uv run serproid-pdf-signer validate documento_assinado.pdf --json
```

---

## Uso por Agentes de IA (MCP e CLI JSON)

O **SerproID PDF Signer** expõe um servidor **MCP (Model Context Protocol)** sobre `stdin`/`stdout` (JSON-RPC 2.0):

```bash
uv run --directory /caminho/para/serproid-pdf-signer-mac serproid-pdf-signer mcp
```

Para restringir o acesso de arquivos a pastas específicas, utilize `--allowed-root` (pode ser repetido):

```bash
uv run --directory /caminho/para/serproid-pdf-signer-mac serproid-pdf-signer mcp \
  --allowed-root "$HOME/Downloads" \
  --allowed-root "$HOME/Documents"
```

### Exemplo de configuração em clientes MCP (Claude Desktop, Cursor, Antigravity, etc.)

```json
{
  "mcpServers": {
    "serproid-pdf-signer": {
      "command": "uv",
      "args": [
        "run",
        "--directory",
        "/caminho/para/serproid-pdf-signer-mac",
        "serproid-pdf-signer",
        "mcp",
        "--allowed-root",
        "/Users/seu-usuario/Downloads",
        "--allowed-root",
        "/Users/seu-usuario/Documents"
      ]
    }
  }
}
```

### Ferramentas MCP disponíveis

| Ferramenta | Descrição |
| --- | --- |
| `serproid_check_environment` | Verifica `libneoidp11.dylib` e os certificados da cadeia ICP-Brasil no macOS. |
| `serproid_list_certificates` | Lista certificados disponíveis no token SerproID (somente leitura, não pede PIN). |
| `pdf_inspect` | Lê número de páginas, dimensões em pontos PDF, assinaturas existentes e sugere posição. |
| `pdf_render_page` | Renderiza uma página em PNG com prévia opcional do carimbo e logo (sem chamar o SerproID). |
| `pdf_preview_signature` | Gera um PDF de prévia visual posicionado para validação de layout antes de assinar. |
| `pdf_sign_serproid` | Assina o PDF em PAdES-B com SerproID e valida offline (envia push de PIN ao celular). |
| `pdf_validate_signature` | Valida offline a assinatura mais recente do PDF contra a cadeia ICP-Brasil. |

---

## Detalhes técnicos da integração `libneoidp11.dylib`

Durante o desenvolvimento no macOS, foram tratados comportamentos específicos do módulo PKCS#11 do SerproID:

1. **Mecanismo RSA raw obrigatório:** `libneoidp11.dylib` expõe `CKM_RSA_PKCS` e `CKM_RSA_PKCS_PSS`, mas não mecanismos combinados como `CKM_SHA256_RSA_PKCS`. O assinador usa `use_raw_mechanism=True` no `pyhanko.sign.pkcs11.PKCS11Signer` (calculando SHA-256 + `DigestInfo` localmente antes de chamar `C_Sign`).
2. **Consulta de chave privada:** a busca padrão do pyHanko inclui `CKA_SIGN=True`, o que faz a biblioteca do SerproID retornar `CKR_ATTRIBUTE_TYPE_INVALID`. O motor filtra apenas por `CKA_CLASS=CKO_PRIVATE_KEY` + `CKA_ID`.
3. **Autenticação externa (`PROTECTED_AUTHENTICATION_PATH`):** o slot do SerproID usa PIN externo no app móvel, com fallback seguro na abertura de sessão e tratamento explícito de `CKR_FUNCTION_CANCELED` após o timeout de ~40 segundos.

---

## Desenvolvedora e Licença

- **Desenvolvido por:** [Ideal Opposite](https://idealopposite.com)
- **Licença:** **PolyForm Shield License 1.0.0** (<https://polyformproject.org/licenses/shield/1.0.0>). Consulte o arquivo [`LICENSE`](LICENSE) para os termos completos.
