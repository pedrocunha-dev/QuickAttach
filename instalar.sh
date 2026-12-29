#!/usr/bin/env bash
# Instala dependências e cria atalho de desktop para o Anexa Fácil.

set -e

SCRIPT_DIR="$(cd "$(dirname "$(realpath "$0")")" && pwd)"
APP_PY="$SCRIPT_DIR/app.py"
PYTHON="$(which python3)"

echo "=== Anexa Fácil — Instalação ==="
echo "Diretório dos scripts : $SCRIPT_DIR"
echo "Python                : $PYTHON ($($PYTHON --version))"
echo ""

# ── 1. Dependências Python ───────────────────────────────────────────────────
echo "[1/3] Instalando dependências Python..."
"$PYTHON" -m pip install --quiet --upgrade pymupdf==1.27.2.2 playwright requests pdfplumber zxing-cpp==3.2.3 pillow
# Janela do programa. Só pacotes prontos: compilar o PyQt exigiria o Qt de desenvolvimento
"$PYTHON" -m pip install --quiet --prefer-binary \
    --only-binary PyQt6,PyQt6-Qt6,PyQt6-sip,PyQt6-WebEngine,PyQt6-WebEngine-Qt6 \
    pywebview==6.2.1 qtpy PyQt6 PyQt6-WebEngine
# Distribuições antigas (Debian 10, Deepin) só têm a libxcb-util.so.0. O Qt pede a .so.1, mas não
# usa nenhuma função dela: basta um atalho dentro da pasta do PyQt
QT_LIB="$("$PYTHON" -c 'import PyQt6, pathlib; print(pathlib.Path(PyQt6.__file__).parent / "Qt6" / "lib")')"
XCB_UTIL="$(PATH="$PATH:/sbin:/usr/sbin" ldconfig -p | awk '/libxcb-util\.so\.0 /{print $NF; exit}')"
if [ -n "$XCB_UTIL" ] && ! PATH="$PATH:/sbin:/usr/sbin" ldconfig -p | grep -q 'libxcb-util\.so\.1 '; then
    ln -sfn "$XCB_UTIL" "$QT_LIB/libxcb-util.so.1"
fi
FALTAM="$(ldd "$QT_LIB/../plugins/platforms/libqxcb.so" | awk '/not found/{print $1}' | sort -u)"
[ -z "$FALTAM" ] || echo "      AVISO: a janela pode não abrir. Bibliotecas do sistema que faltam: $FALTAM"
echo "      OK"

# ── 2. Browser Playwright ────────────────────────────────────────────────────
echo "[2/3] Instalando Chromium (Playwright)..."
"$PYTHON" -m playwright install chromium
echo "      OK"

# ── 3. Atalho .desktop ───────────────────────────────────────────────────────
echo "[3/3] Criando atalho de desktop..."

DESKTOP_CONTENT="[Desktop Entry]
Name=Anexa Fácil
Comment=Comprovantes, notas e recibos no SIENGE
Icon=$SCRIPT_DIR/interface/icone.png
Exec=$PYTHON $APP_PY
Path=$SCRIPT_DIR
Type=Application
Terminal=false
Categories=Office;Finance;
StartupNotify=true"

# Atalhos com o nome usado até a versão 1.3.0
rm -f "$HOME/Desktop/QuickAttach.desktop" "$HOME/.local/share/applications/quickattach.desktop"

# Atalho no Desktop do utilizador
DESKTOP_FILE="$HOME/Desktop/AnexaFacil.desktop"
echo "$DESKTOP_CONTENT" > "$DESKTOP_FILE"
chmod +x "$DESKTOP_FILE"
echo "      Desktop   : $DESKTOP_FILE"

# Entrada no menu de aplicações
APPS_DIR="$HOME/.local/share/applications"
mkdir -p "$APPS_DIR"
echo "$DESKTOP_CONTENT" > "$APPS_DIR/anexafacil.desktop"
echo "      Aplicações: $APPS_DIR/anexafacil.desktop"

echo ""
echo "=== Instalação concluída. ==="
echo "    Abra o Anexa Fácil pelo ícone no Desktop ou pelo menu de aplicações."
