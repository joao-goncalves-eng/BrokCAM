"""Gera as notas de uma release do GitHub a partir do CHANGELOG.md.

Uso::

    python tools/notas_release.py 0.4.1            # imprime as notas em Markdown
    python tools/notas_release.py --check 0.4.1    # só confere versão e CHANGELOG (código 1 = erro)

Usado pelo workflow ``.github/workflows/release.yml``; também serve para conferir à mão antes de
criar a tag. A versão de referência é sempre ``brokcam/__init__.py`` (veja docs/VERSIONAMENTO.md).
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
REPO = "https://github.com/joao-goncalves-eng/BrokCAM"


def package_version() -> str:
    text = (ROOT / "brokcam" / "__init__.py").read_text(encoding="utf-8")
    m = re.search(r'__version__\s*=\s*"([^"]+)"', text)
    if not m:
        raise SystemExit("Não encontrei __version__ em brokcam/__init__.py")
    return m.group(1)


def changelog_section(version: str) -> str | None:
    """Texto da seção ``## [versão]`` do CHANGELOG (sem o título), ou None se não existir."""
    text = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    m = re.search(rf"^## \[{re.escape(version)}\][^\n]*\n(.*?)(?=^## \[|^\[[^\]]+\]:\s|\Z)",
                  text, flags=re.S | re.M)
    return m.group(1).strip() if m else None


def check(version: str) -> list[str]:
    erros = []
    pv = package_version()
    if pv != version:
        erros.append(f"A tag pede a versão {version}, mas brokcam/__init__.py diz {pv}.")
    if changelog_section(version) is None:
        erros.append(f"O CHANGELOG.md não tem a seção '## [{version}] — AAAA-MM-DD'.")
    return erros


def notes(version: str) -> str:
    corpo = changelog_section(version) or "_Sem notas no CHANGELOG._"
    beta = ""
    if "-" in version:
        beta = ("> 🧪 **Versão de teste (pré-release).** Traz recursos novos ainda não validados na máquina "
                "real. Instala por cima da versão estável (mesmas preferências); para voltar, instale a "
                "última versão estável.\n\n")
    return f"""{beta}## Baixar

| Sistema | Arquivo | Como usar |
|---|---|---|
| **Windows 10/11 (64 bits)** — recomendado | `BrokCAM-{version}-windows-x64-instalador.exe` | Execute e siga o assistente. Cria atalhos no Menu Iniciar (e, se quiser, na Área de Trabalho). |
| Windows — portátil | `BrokCAM-{version}-windows-x64.zip` | Extraia e abra `BrokCAM\\BrokCAM.exe`. Não instala nada; bom para pendrive. |
| Linux x86-64 | `BrokCAM-{version}-linux-x64.tar.gz` | `tar -xzf` e rode `BrokCAM/BrokCAM` (ou `BrokCAM/instalar-atalho.sh` para criar o atalho no menu). |

Nenhuma opção precisa de Python instalado. Os executáveis não são assinados: na primeira vez o
Windows SmartScreen pode avisar "editor desconhecido" → *Mais informações → Executar assim mesmo*.
Confira a integridade com `SHA256SUMS.txt`.

Prefere rodar a partir do código-fonte? Veja o [guia de instalação]({REPO}/blob/v{version}/docs/INSTALACAO.md).

> ⚠️ O BrokCAM está em desenvolvimento (0.x). Envio de programa, sonda e heightmap foram
> validados no simulador; faça um corte de teste numa sobra de placa antes do primeiro uso.

## Novidades da {version}

{corpo}
"""


def main(argv: list[str]) -> int:
    args = [a for a in argv if not a.startswith("--")]
    if not args:
        print(__doc__)
        return 2
    version = args[0].lstrip("v")
    if "--check" in argv:
        erros = check(version)
        for e in erros:
            print(f"ERRO: {e}", file=sys.stderr)
        if not erros:
            print(f"ok: versão {version} confere com brokcam/__init__.py e o CHANGELOG.md")
        return 1 if erros else 0
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
    print(notes(version))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
