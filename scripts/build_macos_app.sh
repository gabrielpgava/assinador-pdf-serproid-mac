#!/bin/bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
REPO_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
cd "$REPO_DIR"

APP_NAME="SerproID PDF Signer"
BUNDLE_ID="com.idealopposite.serproid-pdf-signer"
ICON_FILE="src/serproid_pdf_signer/assets/AppIcon.icns"

if [ ! -f "$ICON_FILE" ]; then
    QT_QPA_PLATFORM=offscreen uv run python scripts/generate_icon.py
fi

uv run --extra build pyinstaller \
    --noconfirm \
    --clean \
    --windowed \
    --specpath build \
    --name "$APP_NAME" \
    --icon "$REPO_DIR/$ICON_FILE" \
    --osx-bundle-identifier "$BUNDLE_ID" \
    --add-data "$REPO_DIR/src/serproid_pdf_signer/assets:serproid_pdf_signer/assets" \
    --collect-submodules pyhanko \
    --collect-data pyhanko \
    --collect-submodules pyhanko_certvalidator \
    --collect-all pypdfium2 \
    --collect-submodules pkcs11 \
    "$REPO_DIR/scripts/entrypoint_mac.py"

PLIST="dist/${APP_NAME}.app/Contents/Info.plist"
if [ -f "$PLIST" ] && [ -x /usr/libexec/PlistBuddy ]; then
    /usr/libexec/PlistBuddy -c "Delete :CFBundleDisplayName" "$PLIST" >/dev/null 2>&1 || true
    /usr/libexec/PlistBuddy -c "Add :CFBundleDisplayName string ${APP_NAME}" "$PLIST"
    /usr/libexec/PlistBuddy -c "Delete :CFBundleShortVersionString" "$PLIST" >/dev/null 2>&1 || true
    /usr/libexec/PlistBuddy -c "Add :CFBundleShortVersionString string 0.1.0" "$PLIST"
    /usr/libexec/PlistBuddy -c "Delete :CFBundleVersion" "$PLIST" >/dev/null 2>&1 || true
    /usr/libexec/PlistBuddy -c "Add :CFBundleVersion string 0.1.0" "$PLIST"
    /usr/libexec/PlistBuddy -c "Delete :NSHumanReadableCopyright" "$PLIST" >/dev/null 2>&1 || true
    /usr/libexec/PlistBuddy -c "Add :NSHumanReadableCopyright string Copyright © 2026 Ideal Opposite" "$PLIST"
    /usr/libexec/PlistBuddy -c "Delete :NSHighResolutionCapable" "$PLIST" >/dev/null 2>&1 || true
    /usr/libexec/PlistBuddy -c "Add :NSHighResolutionCapable bool true" "$PLIST"
    /usr/libexec/PlistBuddy -c "Delete :CFBundleDocumentTypes" "$PLIST" >/dev/null 2>&1 || true
    /usr/libexec/PlistBuddy -c "Add :CFBundleDocumentTypes array" "$PLIST"
    /usr/libexec/PlistBuddy -c "Add :CFBundleDocumentTypes:0 dict" "$PLIST"
    /usr/libexec/PlistBuddy -c "Add :CFBundleDocumentTypes:0:CFBundleTypeName string PDF Document" "$PLIST"
    /usr/libexec/PlistBuddy -c "Add :CFBundleDocumentTypes:0:CFBundleTypeRole string Editor" "$PLIST"
    /usr/libexec/PlistBuddy -c "Add :CFBundleDocumentTypes:0:LSHandlerRank string Alternate" "$PLIST"
    /usr/libexec/PlistBuddy -c "Add :CFBundleDocumentTypes:0:LSItemContentTypes array" "$PLIST"
    /usr/libexec/PlistBuddy -c "Add :CFBundleDocumentTypes:0:LSItemContentTypes:0 string com.adobe.pdf" "$PLIST"
    /usr/libexec/PlistBuddy -c "Add :CFBundleDocumentTypes:0:CFBundleTypeExtensions array" "$PLIST"
    /usr/libexec/PlistBuddy -c "Add :CFBundleDocumentTypes:0:CFBundleTypeExtensions:0 string pdf" "$PLIST"
fi

echo "Bundle macOS gerado em: dist/${APP_NAME}.app"
