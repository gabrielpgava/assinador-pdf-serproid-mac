#!/bin/bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
REPO_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
cd "$REPO_DIR"

APP_NAME="Assinador PDF SerproID"
BUNDLE_ID="com.idealopposite.assinador-pdf-serproid"
APP_VERSION="$(python3 -c 'import tomllib; print(tomllib.load(open("pyproject.toml","rb"))["project"]["version"])')"
ICON_ICNS="src/serproid_pdf_signer/assets/AppIcon.icns"
ICON_PNG="src/serproid_pdf_signer/assets/icon.png"
ENTITLEMENTS="$REPO_DIR/scripts/entitlements.plist"

if [ ! -f "$ICON_ICNS" ] || [ ! -f "$ICON_PNG" ]; then
    swift scripts/generate_icon.swift
fi

resolve_sign_identity() {
    if [ -n "${APPLE_SIGN_IDENTITY:-}" ]; then
        printf '%s\n' "$APPLE_SIGN_IDENTITY"
        return 0
    fi
    if [ "${SIGN_MODE:-auto}" = "adhoc" ]; then
        printf '%s\n' "-"
        return 0
    fi
    local dev_id
    dev_id="$(security find-identity -v -p codesigning 2>/dev/null | sed -n 's/.*"Developer ID Application: \([^"]*\)".*/Developer ID Application: \1/p' | head -n 1 || true)"
    if [ -n "$dev_id" ]; then
        printf '%s\n' "$dev_id"
        return 0
    fi
    if [ "${REQUIRE_DEVELOPER_ID:-0}" = "1" ]; then
        echo "Erro: certificado 'Developer ID Application' não encontrado no Keychain." >&2
        echo "Instale o certificado no Keychain ou defina APPLE_SIGN_IDENTITY." >&2
        exit 1
    fi
    echo "Aviso: 'Developer ID Application' não encontrado; usando assinatura ad-hoc (-)." >&2
    printf '%s\n' "-"
}

SIGN_IDENTITY="$(resolve_sign_identity)"
echo "Identidade de assinatura selecionada: $SIGN_IDENTITY"

# 1. Compilar motor Python leve (sem Qt/PySide6)
uv run --extra build pyinstaller \
    --noconfirm \
    --clean \
    --console \
    --onedir \
    --specpath build \
    --name "serproid-engine" \
    --collect-submodules pyhanko \
    --collect-data pyhanko \
    --collect-submodules pyhanko_certvalidator \
    --collect-all pypdfium2 \
    --collect-submodules pkcs11 \
    "$REPO_DIR/scripts/entrypoint_mac.py"

# 2. Compilar interface nativa SwiftUI + PDFKit em Release
pushd "$REPO_DIR/macos" >/dev/null
swift build -c release
SWIFT_BIN_DIR="$(swift build -c release --show-bin-path)"
popd >/dev/null

SWIFT_BIN="${SWIFT_BIN_DIR}/AssinadorPDFSerproID"
if [ ! -x "$SWIFT_BIN" ]; then
    echo "Erro: binário SwiftUI não encontrado em $SWIFT_BIN" >&2
    exit 1
fi

# 3. Montar bundle .app nativo
APP_DIR="$REPO_DIR/dist/${APP_NAME}.app"
rm -rf "$APP_DIR"
mkdir -p "$APP_DIR/Contents/MacOS" "$APP_DIR/Contents/Resources"

cp "$SWIFT_BIN" "$APP_DIR/Contents/MacOS/$APP_NAME"
chmod +x "$APP_DIR/Contents/MacOS/$APP_NAME"
cp -R "$REPO_DIR/dist/serproid-engine" "$APP_DIR/Contents/Resources/serproid-engine"
cp "$REPO_DIR/$ICON_ICNS" "$APP_DIR/Contents/Resources/AppIcon.icns"
cp "$REPO_DIR/$ICON_PNG" "$APP_DIR/Contents/Resources/icon.png"

cat > "$APP_DIR/Contents/Info.plist" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>CFBundleDevelopmentRegion</key>
    <string>pt_BR</string>
    <key>CFBundleDisplayName</key>
    <string>${APP_NAME}</string>
    <key>CFBundleExecutable</key>
    <string>${APP_NAME}</string>
    <key>CFBundleIconFile</key>
    <string>AppIcon.icns</string>
    <key>CFBundleIdentifier</key>
    <string>${BUNDLE_ID}</string>
    <key>CFBundleInfoDictionaryVersion</key>
    <string>6.0</string>
    <key>CFBundleName</key>
    <string>${APP_NAME}</string>
    <key>CFBundlePackageType</key>
    <string>APPL</string>
    <key>CFBundleShortVersionString</key>
    <string>${APP_VERSION}</string>
    <key>CFBundleVersion</key>
    <string>${APP_VERSION}</string>
    <key>LSMinimumSystemVersion</key>
    <string>14.0</string>
    <key>NSHighResolutionCapable</key>
    <true/>
    <key>NSHumanReadableCopyright</key>
    <string>Copyright © 2026 Ideal Opposite</string>
    <key>CFBundleDocumentTypes</key>
    <array>
        <dict>
            <key>CFBundleTypeName</key>
            <string>PDF Document</string>
            <key>CFBundleTypeRole</key>
            <string>Editor</string>
            <key>LSHandlerRank</key>
            <string>Alternate</string>
            <key>LSItemContentTypes</key>
            <array>
                <string>com.adobe.pdf</string>
            </array>
            <key>CFBundleTypeExtensions</key>
            <array>
                <string>pdf</string>
            </array>
        </dict>
    </array>
</dict>
</plist>
EOF

# 4. Assinatura bottom-up (Developer ID com Hardened Runtime ou ad-hoc)
ENGINE_DIR="$APP_DIR/Contents/Resources/serproid-engine"
if [ "$SIGN_IDENTITY" = "-" ]; then
    find "$ENGINE_DIR" -type f \( -name "*.dylib" -o -name "*.so" -o -perm -111 \) -print0 | \
        xargs -0 -I{} codesign --force --sign - "{}"
    codesign --force --sign - "$APP_DIR/Contents/MacOS/$APP_NAME"
    codesign --force --sign - "$APP_DIR"
else
    # Bibliotecas compartilhadas (.dylib / .so)
    while IFS= read -r -d '' libfile; do
        codesign --force --sign "$SIGN_IDENTITY" --timestamp "$libfile"
    done < <(find "$ENGINE_DIR" -type f \( -name "*.dylib" -o -name "*.so" \) -print0)

    # Binários executáveis dentro do motor Python (inclui serproid-engine)
    while IFS= read -r -d '' binfile; do
        codesign --force --sign "$SIGN_IDENTITY" --options runtime --timestamp --entitlements "$ENTITLEMENTS" "$binfile"
    done < <(find "$ENGINE_DIR" -type f -perm -111 ! -name "*.dylib" ! -name "*.so" -print0)

    # Executável principal SwiftUI e bundle .app
    codesign --force --sign "$SIGN_IDENTITY" --options runtime --timestamp --entitlements "$ENTITLEMENTS" "$APP_DIR/Contents/MacOS/$APP_NAME"
    codesign --force --sign "$SIGN_IDENTITY" --options runtime --timestamp --entitlements "$ENTITLEMENTS" "$APP_DIR"
fi

codesign --verify --deep --strict --verbose=2 "$APP_DIR"
echo "Bundle nativo SwiftUI gerado e assinado em: dist/${APP_NAME}.app (Assinado com: ${SIGN_IDENTITY})"
