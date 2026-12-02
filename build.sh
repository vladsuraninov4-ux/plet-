#!/usr/bin/env bash
# Сборка локального AppImage «Плеть».
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BUILD="$ROOT/build"
APPDIR="$BUILD/Plet.AppDir"
DIST="$ROOT/dist"
TOOL="$BUILD/appimagetool"

need() {
    command -v "$1" >/dev/null 2>&1 || {
        echo "Не найдено: $1" >&2
        exit 1
    }
}

need python3
need mksquashfs
need curl

mkdir -p "$BUILD" "$DIST"

if [ ! -x "$TOOL" ]; then
    echo "Скачиваю appimagetool…"
    curl -fL -o "$TOOL" \
        "https://github.com/AppImage/appimagetool/releases/download/continuous/appimagetool-x86_64.AppImage"
    chmod +x "$TOOL"
fi

echo "Собираю AppDir…"
rm -rf "$APPDIR"
mkdir -p "$APPDIR/usr/share/plet/assets" \
         "$APPDIR/usr/share/applications" \
         "$APPDIR/usr/share/icons/hicolor/256x256/apps" \
         "$APPDIR/usr/share/metainfo"

install -m644 "$ROOT/plet.py" "$APPDIR/usr/share/plet/plet.py"
install -m644 "$ROOT/assets/whip.png" \
              "$ROOT/assets/plet.png" \
              "$ROOT/assets/crack.wav" "$APPDIR/usr/share/plet/assets/"
install -m644 "$ROOT/assets/plet.png" "$APPDIR/plet.png"
install -m644 "$ROOT/assets/plet.png" "$APPDIR/usr/share/icons/hicolor/256x256/apps/plet.png"
install -m644 "$ROOT/packaging/plet.desktop" "$APPDIR/plet.desktop"
install -m644 "$ROOT/packaging/plet.desktop" "$APPDIR/usr/share/applications/plet.desktop"
install -m644 "$ROOT/packaging/org.plet.Whip.appdata.xml" "$APPDIR/usr/share/metainfo/"
install -m755 "$ROOT/packaging/AppRun" "$APPDIR/AppRun"

echo "Собираю AppImage…"
ARCH=x86_64 "$TOOL" --appimage-extract-and-run "$APPDIR" "$DIST/Plet-x86_64.AppImage"

echo
echo "Готово: $DIST/Plet-x86_64.AppImage"
