#!/usr/bin/env sh
# Cria o atalho do BrokCAM no menu de aplicativos do Linux (padrão freedesktop).
#
# Funciona nos dois jeitos de usar o BrokCAM no Linux:
#   - pacote pronto (BrokCAM-<versão>-linux-x64.tar.gz): este script vem como
#     BrokCAM/instalar-atalho.sh, ao lado do executável BrokCAM/BrokCAM;
#   - código-fonte: rode  sh tools/instalar_linux.sh  na pasta do repositório
#     (usa .venv/bin/python run.py — crie o .venv antes, veja docs/INSTALACAO.md).
#
# Não precisa de sudo: grava só em ~/.local/share/applications.
# Para remover: sh instalar-atalho.sh --remover
set -eu

DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
APPS="${XDG_DATA_HOME:-$HOME/.local/share}/applications"
DESKTOP="$APPS/brokcam.desktop"

if [ "${1:-}" = "--remover" ]; then
    rm -f "$DESKTOP"
    echo "Atalho removido: $DESKTOP"
    exit 0
fi

if [ -x "$DIR/BrokCAM" ]; then
    # pacote pronto (PyInstaller)
    EXEC="\"$DIR/BrokCAM\" %F"
    ICON="$DIR/_internal/brokcam/ui/assets/brokcam-256.png"
    WORKDIR="$DIR"
else
    # código-fonte: este script fica em tools/
    ROOT=$(CDPATH= cd -- "$DIR/.." && pwd)
    if [ ! -x "$ROOT/.venv/bin/python" ]; then
        echo "Não encontrei $ROOT/.venv/bin/python."
        echo "Crie o ambiente antes:  python3 -m venv .venv && .venv/bin/pip install -r requirements.txt"
        exit 1
    fi
    EXEC="\"$ROOT/.venv/bin/python\" \"$ROOT/run.py\" %F"
    ICON="$ROOT/brokcam/ui/assets/brokcam-256.png"
    WORKDIR="$ROOT"
fi

mkdir -p "$APPS"
cat > "$DESKTOP" <<EOF
[Desktop Entry]
Type=Application
Name=BrokCAM
GenericName=CAM para PCB
Comment=Do Gerber à placa fresada: CAM para fresadoras e lasers GRBL
Exec=$EXEC
Path=$WORKDIR
Icon=$ICON
Terminal=false
Categories=Development;Electronics;Engineering;
Keywords=PCB;Gerber;Excellon;GRBL;CNC;G-code;
EOF
chmod +x "$DESKTOP"
command -v update-desktop-database >/dev/null 2>&1 && update-desktop-database "$APPS" >/dev/null 2>&1 || true

echo "Atalho criado: $DESKTOP"
echo "Procure por \"BrokCAM\" no menu de aplicativos."
