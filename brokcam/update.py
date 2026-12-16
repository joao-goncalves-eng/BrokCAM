"""Atualização do BrokCAM pelas releases do GitHub (sem Qt).

Ao abrir, o programa pergunta à API do GitHub qual é a release mais nova. Se for mais nova que
:data:`brokcam.__version__`, a interface oferece atualizar:

* **instalado pelo instalador do Windows** — baixa ``BrokCAM-X.Y.Z-windows-x64-instalador.exe``,
  confere o SHA-256 com o ``SHA256SUMS.txt`` da mesma release, fecha o BrokCAM e roda o
  instalador em modo silencioso; ele reabre o programa já atualizado (``/RELAUNCH=1``);
* **versão portátil (.zip), Linux ou código-fonte** — abre a página da release para baixar.

Só fala com ``api.github.com`` e ``github.com`` por HTTPS e nunca roda um arquivo cujo SHA-256
não confere. Funções puras e testáveis; a interface roda :func:`check_for_update` e
:func:`download` numa thread.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import ssl
import sys
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from brokcam.core.params import ParamGroup, ParamSpec, register

__all__ = ["UPDATE_GROUP", "ReleaseInfo", "Asset", "parse_version", "is_newer", "check_for_update",
           "pick_asset", "install_kind", "download", "verify_sha256", "installer_command", "REPO"]

REPO = "joao-goncalves-eng/BrokCAM"
API_RELEASES = f"https://api.github.com/repos/{REPO}/releases?per_page=15"
RELEASES_PAGE = f"https://github.com/{REPO}/releases"
_ALLOWED_HOSTS = ("https://github.com/", "https://api.github.com/", "https://objects.githubusercontent.com/",
                  "https://release-assets.githubusercontent.com/")

UPDATE_GROUP = register(ParamGroup(
    key="updates",
    title="Atualizações",
    description=(
        "O BrokCAM confere no GitHub, ao abrir, se existe uma versão mais nova e oferece "
        "atualizar. Instalado pelo instalador do Windows, ele baixa o instalador novo, confere a "
        "assinatura SHA-256, fecha, atualiza e abre de novo sozinho. Na versão portátil, no Linux "
        "ou rodando do código-fonte, abre a página da versão para você baixar."),
    params=(
        ParamSpec("check_on_start", "Procurar atualizações ao abrir", "bool", True,
                  "Ligado: alguns segundos depois de abrir, o BrokCAM consulta as versões publicadas "
                  "no GitHub (uma consulta pequena, em segundo plano, sem atrasar a abertura). Sem "
                  "internet, nada acontece. Desligado: só quando você usar Ajuda › Procurar "
                  "atualizações."),
        ParamSpec("prerelease", "Incluir versões de teste (beta)", "bool", False,
                  "Ligado: também oferece versões beta (ex.: 0.6.0-beta.1), que trazem recursos novos "
                  "antes, mas podem ter defeitos. Desligado (recomendado): só versões estáveis."),
    ),
))


# --------------------------------------------------------------------------- versões

def parse_version(text: str) -> tuple[Any, ...]:
    """``"v0.5.0-beta.2"`` → chave comparável (SemVer: ``0.5.0-beta.2 < 0.5.0``)."""
    s = str(text or "").strip().lstrip("vV")
    m = re.match(r"^(\d+)(?:\.(\d+))?(?:\.(\d+))?(?:-([0-9A-Za-z.\-]+))?", s)
    if not m:
        return (0, 0, 0, 0, ())
    nums = tuple(int(g or 0) for g in m.groups()[:3])
    pre = m.group(4)
    if not pre:
        return (*nums, 1, ())
    parts = tuple((0, int(p), "") if p.isdigit() else (1, 0, p.lower()) for p in pre.split("."))
    return (*nums, 0, parts)


def is_newer(remote: str, local: str) -> bool:
    return parse_version(remote) > parse_version(local)


def is_prerelease(version: str) -> bool:
    return parse_version(version)[3] == 0


# --------------------------------------------------------------------------- releases

@dataclass(frozen=True)
class Asset:
    name: str
    url: str
    size: int = 0


@dataclass(frozen=True)
class ReleaseInfo:
    version: str
    tag: str
    name: str
    notes: str
    page: str
    prerelease: bool
    assets: tuple[Asset, ...] = field(default_factory=tuple)

    def asset(self, name: str) -> Asset | None:
        return next((a for a in self.assets if a.name == name), None)


def _context() -> ssl.SSLContext:
    ctx = ssl.create_default_context()
    try:  # executável do Linux: certificados do certifi, se o sistema não tiver
        import certifi  # type: ignore[import-not-found]
        ctx.load_verify_locations(certifi.where())
    except Exception:  # noqa: BLE001
        pass
    return ctx


def _user_agent() -> str:
    from brokcam import __version__
    return f"BrokCAM/{__version__} (+https://github.com/{REPO})"


def _get(url: str, timeout: float) -> bytes:
    if not url.startswith(_ALLOWED_HOSTS):
        raise ValueError(f"Endereço não permitido para atualização: {url}")
    req = urllib.request.Request(url, headers={"User-Agent": _user_agent(),
                                               "Accept": "application/vnd.github+json"})
    with urllib.request.urlopen(req, timeout=timeout, context=_context()) as r:  # noqa: S310
        return r.read()


def parse_releases(data: Any) -> list[ReleaseInfo]:
    out: list[ReleaseInfo] = []
    for r in data if isinstance(data, list) else []:
        if not isinstance(r, dict) or r.get("draft"):
            continue
        tag = str(r.get("tag_name") or "")
        if not re.match(r"^v?\d+\.\d+", tag):
            continue
        assets = tuple(Asset(str(a.get("name", "")), str(a.get("browser_download_url", "")), int(a.get("size") or 0))
                       for a in r.get("assets") or [] if isinstance(a, dict))
        out.append(ReleaseInfo(version=tag.lstrip("vV"), tag=tag, name=str(r.get("name") or tag),
                               notes=str(r.get("body") or ""), page=str(r.get("html_url") or RELEASES_PAGE),
                               prerelease=bool(r.get("prerelease")) or is_prerelease(tag), assets=assets))
    return out


def changes_text(notes: str) -> str:
    """Só as novidades das notas da release (tira a tabela "Baixar" que vem antes)."""
    m = re.search(r"^##\s*Novidades[^\n]*\n", notes or "", flags=re.M)
    return (notes[m.end():] if m else notes or "").strip()


def latest_release(releases: list[ReleaseInfo], include_prerelease: bool = False) -> ReleaseInfo | None:
    cands = [r for r in releases if include_prerelease or not r.prerelease]
    return max(cands, key=lambda r: parse_version(r.version), default=None)


def check_for_update(current: str, include_prerelease: bool = False, timeout: float = 8.0,
                     fetch: Callable[[str, float], bytes] | None = None) -> ReleaseInfo | None:
    """Release mais nova que ``current``, ou ``None``. Erros de rede sobem como exceção."""
    raw = (fetch or _get)(API_RELEASES, timeout)
    rel = latest_release(parse_releases(json.loads(raw.decode("utf-8"))), include_prerelease)
    return rel if rel is not None and is_newer(rel.version, current) else None


# --------------------------------------------------------------------------- instalação

def install_kind(executable: str | None = None, frozen: bool | None = None, platform: str | None = None) -> str:
    """Como este BrokCAM foi instalado: ``"installer"`` (Windows, instalador Inno Setup),
    ``"portable"`` (executável sem instalador: .zip ou Linux) ou ``"source"`` (``run.py``)."""
    frozen = bool(getattr(sys, "frozen", False)) if frozen is None else frozen
    platform = platform or sys.platform
    if not frozen:
        return "source"
    folder = Path(executable or sys.executable).resolve().parent
    if platform == "win32" and any(folder.glob("unins*.exe")):
        return "installer"
    return "portable"


def pick_asset(rel: ReleaseInfo, kind: str, platform: str | None = None) -> Asset | None:
    platform = platform or sys.platform
    if kind == "installer" and platform == "win32":
        return next((a for a in rel.assets if a.name.endswith("-windows-x64-instalador.exe")), None)
    if platform == "win32":
        return next((a for a in rel.assets if a.name.endswith("-windows-x64.zip")), None)
    return next((a for a in rel.assets if a.name.endswith("-linux-x64.tar.gz")), None)


def download(url: str, dest: Path, progress: Callable[[float, str], None] | None = None,
             cancel: Callable[[], bool] | None = None, timeout: float = 30.0) -> Path:
    """Baixa ``url`` para ``dest`` (arquivo ``.part`` até terminar)."""
    if not url.startswith(_ALLOWED_HOSTS):
        raise ValueError(f"Endereço não permitido para atualização: {url}")
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    part = dest.with_suffix(dest.suffix + ".part")
    req = urllib.request.Request(url, headers={"User-Agent": _user_agent()})
    with urllib.request.urlopen(req, timeout=timeout, context=_context()) as r, open(part, "wb") as fh:  # noqa: S310
        total = int(r.headers.get("Content-Length") or 0)
        got = 0
        while True:
            if cancel is not None and cancel():
                raise InterruptedError("Download cancelado.")
            chunk = r.read(256 * 1024)
            if not chunk:
                break
            fh.write(chunk)
            got += len(chunk)
            if progress is not None:
                mb = got / 1_048_576
                progress(got / total if total else 0.0,
                         f"Baixando… {mb:.1f} de {total / 1_048_576:.1f} MB" if total else f"Baixando… {mb:.1f} MB")
    os.replace(part, dest)
    return dest


def sha256_of(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def verify_sha256(path: Path, sums_text: str, name: str | None = None) -> bool:
    """Confere ``path`` com a linha de ``name`` no ``SHA256SUMS.txt`` (formato ``sha256sum``)."""
    name = name or Path(path).name
    for line in sums_text.splitlines():
        parts = line.strip().split()
        if len(parts) >= 2 and parts[-1].lstrip("*") == name:
            return parts[0].lower() == sha256_of(Path(path))
    return False


def installer_command(installer: Path, log_file: Path | None = None) -> list[str]:
    """Linha de comando do instalador Inno Setup para atualizar em silêncio e reabrir o programa."""
    cmd = [str(installer), "/SILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/CLOSEAPPLICATIONS", "/RELAUNCH=1"]
    if log_file is not None:
        cmd.append(f"/LOG={log_file}")
    return cmd
