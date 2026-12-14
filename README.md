# SerproID PDF Signer para macOS

Aplicativo desktop em Python, CLI estruturada (`--json`) e servidor **MCP (Model Context Protocol)** focados em **macOS** para assinar documentos PDF com certificado digital em nuvem **SerproID** (ICP-Brasil / e-CPF / e-CNPJ via PKCS#11).

> **Por que este aplicativo existe?**
> No macOS, o **SerproID Desktop** não instala o certificado no Keychain nem registra um driver CryptoTokenKit — ele expõe o token exclusivamente pela biblioteca PKCS#11 `libneoidp11.dylib`. Por isso, aplicativos que leem apenas o Keychain do macOS não enxergam o certificado SerproID. Este projeto conversa diretamente com a `libneoidp11.dylib` e gera assinaturas **PAdES-B (`ETSI.CAdES.detached`)** com a cadeia ICP-Brasil embutida.

---

## Principais recursos

- **Focado em macOS (Apple Silicon & Intel):** descoberta automática da `libneoidp11.dylib` em `/Applications/SerproID Desktop.app` (ou `NeoID Desktop.app`) e carregamento automático das cadeias ICP-Brasil instaladas junto ao app.
- **Posicionamento visual interativo (GUI PySide6):**
  - Visualize qualquer página do PDF em alta resolução (`pypdfium2`).
  - Arraste o quadro de assinatura e redimensione pelos 4 cantos diretamente sobre a página, ou ajuste `Página`, `X`, `Y`, `Largura` e `Altura` em pontos PDF com sincronização em tempo real.
  - Suporte opcional a **logo personalizado (PNG/JPG com transparência)** à esquerda do carimbo, além de texto adicional, motivo, local e opção de ocultar/exibir borda.
  - Assinatura executada em background com contador regressivo de **40 segundos** (tempo limite da aprovação por push/PIN no celular pelo SerproID).
  - Atalhos pós-assinatura para abrir no **Finder** ou no **Preview/Visualização**.
- **Pronto para Agentes de IA (MCP + CLI JSON + Skill):**
  - Servidor **MCP nativo via `stdio`** (sem dependências extras) com 7 ferramentas: inspeção de PDF, renderização de prévia visual em PNG/PDF *sem* disparar pedido de PIN, assinatura SerproID e validação offline.
  - CLI completa com saída `--json` e guia de uso em [`skills/serproid-pdf-signer/SKILL.md`](skills/serproid-pdf-signer/SKILL.md).
- **Segurança em drives na nuvem:** grava em arquivo temporário local, valida criptograficamente a assinatura e só então copia para o destino (evita corrupção em iCloud Drive, Google Drive ou montagens FUSE).

---

## Pré-requisitos (macOS)

1. **macOS** (Apple Silicon ou Intel) com [**SerproID Desktop**](https://servicos.serpro.gov.br/serproid/) instalado em `/Applications` e pareado com seu celular.
2. [**uv**](https://docs.astral.sh/uv/) (recomendado) ou **Python 3.11+**.

> **Nota sobre o PIN no celular:** ao assinar com o SerproID, a biblioteca `libneoidp11.dylib` envia uma notificação para o aplicativo **SerproID** no seu telefone e aguarda cerca de **40 segundos** pela confirmação do PIN. Deixe o celular por perto antes de clicar em **Assinar PDF com SerproID**.

---

## Como executar no macOS

### 1. Interface Gráfica (GUI)

```bash
git clone https://github.com/gabrielpgava/serproid-pdf-signer-mac.git
cd serproid-pdf-signer-mac
uv run serproid-pdf-signer
```

Ou clique duas vezes no atalho [`scripts/run-mac.command`](scripts/run-mac.command) no Finder, ou passe um PDF diretamente:

```bash
uv run serproid-pdf-signer /caminho/para/documento.pdf
```

### 2. Linha de comando (CLI)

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

O projeto expõe um servidor **MCP (Model Context Protocol)** sobre `stdin`/`stdout` (JSON-RPC 2.0):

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

### Solução de problemas

- **"Biblioteca PKCS#11 não encontrada":** confirme que `/Applications/SerproID Desktop.app` existe. Caso esteja em outro caminho, defina a variável de ambiente `SERPROID_PKCS11_LIB=/caminho/libneoidp11.dylib`.
- **"A assinatura expirou ou foi cancelada no celular":** abra o aplicativo SerproID no celular antes de assinar e aprove em até 40 segundos.
- **Módulo com múltiplos certificados ou token sem chave privada:** clique em **Atualizar** ou execute `serproid-pdf-signer certs --json` para inspecionar o `cert_id_hex`.

---

## Desenvolvimento e testes

```bash
uv run --extra dev pytest -v
```

Os testes cobrem conversão/clamping de coordenadas, assinatura PAdES-B offline com chave RSA efêmera (com logo RGBA transparente, sem logo, invisível e múltiplas assinaturas), descoberta PKCS#11 e todas as ferramentas do servidor MCP incluindo `--allowed-root`.

---

## Licença

Este projeto é distribuído sob a **PolyForm Shield License 1.0.0** (<https://polyformproject.org/licenses/shield/1.0.0>). Consulte o arquivo [`LICENSE`](LICENSE) para os termos completos.
