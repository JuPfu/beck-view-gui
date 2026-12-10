#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")"

APP_NAME="beck-view-gui"
SPEC_FILE="${APP_NAME}.spec"

rm -rf build dist
rm -f ./*.c ./*.so

python -m pip install --upgrade pip setuptools wheel cython pyinstaller tk ttkbootstrap

# Verfügbarkeit von ttkbootstrap prüfen
python -c "import ttkbootstrap; print('ttkbootstrap:', ttkbootstrap.__version__)"

# Cython-Erweiterungen dorthin bauen, wo die .spec sie erwartet
mkdir -p build/cython_ext build/temp
python setup.py build_ext \
    --build-lib build/cython_ext \
    --build-temp build/temp

# Prüfen, ob Erweiterungen entstanden sind
if ! find build/cython_ext -name '*.so' | grep -q .; then
    echo "[ERROR] Keine kompilierten .so-Erweiterungen in build/cython_ext gefunden." >&2
    exit 1
fi

# Executable bauen (gleiche Parameter wie in install.bat)
python -m PyInstaller "$SPEC_FILE" \
    --noconfirm --clean \
    --distpath dist \
    --workpath build/pyinstaller

# Executable ins Projektverzeichnis kopieren
cp -f "dist/${APP_NAME}-bundle/${APP_NAME}" .
chmod +x "./${APP_NAME}"

echo "Executable ${APP_NAME} ready in $(pwd -P)"