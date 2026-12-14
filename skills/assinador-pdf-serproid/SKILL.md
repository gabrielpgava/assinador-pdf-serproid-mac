---
name: assinador-pdf-serproid
description: Assinar documentos PDF no macOS usando o certificado digital em nuvem SerproID (ICP-Brasil / PKCS#11 via libneoidp11.dylib), com inspeção de páginas, prévia visual com logo opcional, posicionamento exato e validação PAdES-B offline. Use quando o usuário pedir para assinar, posicionar assinatura ou validar PDFs no macOS com SerproID.
---

# Assinador PDF SerproID (macOS)

Aplicativo nativo macOS e ferramenta CLI/MCP (desenvolvidos por [Ideal Opposite](https://idealopposite.com)) para assinar PDFs com o **SerproID** via PKCS#11 (`libneoidp11.dylib`).

## Fluxo obrigatório para agentes de IA

1. **Verificar ambiente e certificados (sem acionar PIN):**
   - MCP: `serproid_check_environment` e `serproid_list_certificates`
   - CLI: `uv run assinador-pdf-serproid certs --json`
2. **Inspecionar o PDF e escolher coordenadas:**
   - MCP: `pdf_inspect` (retorna dimensões em pontos PDF com origem no canto inferior esquerdo, lista de assinaturas e `suggested_box`)
   - CLI: `uv run assinador-pdf-serproid inspect documento.pdf --json`
3. **Gerar prévia visual ANTES de pedir o PIN:**
   - MCP: `pdf_render_page` (com `box`, `logo_path`, `signer_cn`) ou `pdf_preview_signature`
   - CLI: `uv run assinador-pdf-serproid preview documento.pdf --out /tmp/preview.png --page last --box x0,y0,x1,y1 --logo logo.png --json`
   - Inspecione o PNG gerado para confirmar que o carimbo não sobrepõe texto ou linhas.
4. **Avisar o usuário sobre a janela de 40 segundos:**
   - O módulo `libneoidp11.dylib` envia um push para o aplicativo **SerproID** no celular do usuário e aguarda cerca de **40 segundos** (`20` tentativas de polling) antes de retornar `CKR_FUNCTION_CANCELED`.
   - Sempre avise o usuário imediatamente antes de disparar `pdf_sign_serproid` ou `assinador-pdf-serproid sign`.
5. **Assinar e validar:**
   - MCP: `pdf_sign_serproid` (sempre grave em um arquivo novo `_assinado.pdf`) e confirme com `pdf_validate_signature`.
   - CLI: `uv run assinador-pdf-serproid sign documento.pdf -o documento_assinado.pdf --page last --box x0,y0,x1,y1 --logo logo.png --json`
   - Validação: `uv run assinador-pdf-serproid validate documento_assinado.pdf --json`
