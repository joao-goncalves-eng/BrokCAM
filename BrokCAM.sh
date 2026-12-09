#!/usr/bin/env sh
# Abre o BrokCAM a partir do código-fonte no Linux/macOS (equivalente ao BrokCAM.bat do Windows).
# Requer o ambiente .venv criado conforme docs/INSTALACAO.md.
cd "$(dirname -- "$0")" || exit 1
if [ ! -x .venv/bin/python ]; then
    echo "Ambiente .venv não encontrado. Crie com:"
    echo "  python3 -m venv .venv && .venv/bin/pip install -r requirements.txt"
    exit 1
fi
exec .venv/bin/python run.py "$@"
