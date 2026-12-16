"""Atualização automática (brokcam.update) — sem rede: as respostas do GitHub são simuladas."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from brokcam import update as up


def _rel(tag: str, prerelease: bool = False, draft: bool = False) -> dict:
    v = tag.lstrip("v")
    return {"tag_name": tag, "name": f"BrokCAM {v}", "body": f"## [{v}]\n- novidade", "draft": draft,
            "prerelease": prerelease, "html_url": f"https://github.com/{up.REPO}/releases/tag/{tag}",
            "assets": [
                {"name": f"BrokCAM-{v}-windows-x64-instalador.exe", "size": 10,
                 "browser_download_url": f"https://github.com/{up.REPO}/releases/download/{tag}/BrokCAM-{v}-windows-x64-instalador.exe"},
                {"name": f"BrokCAM-{v}-windows-x64.zip", "size": 10,
                 "browser_download_url": f"https://github.com/{up.REPO}/releases/download/{tag}/BrokCAM-{v}-windows-x64.zip"},
                {"name": f"BrokCAM-{v}-linux-x64.tar.gz", "size": 10,
                 "browser_download_url": f"https://github.com/{up.REPO}/releases/download/{tag}/BrokCAM-{v}-linux-x64.tar.gz"},
                {"name": "SHA256SUMS.txt", "size": 1,
                 "browser_download_url": f"https://github.com/{up.REPO}/releases/download/{tag}/SHA256SUMS.txt"},
            ]}


def _fetch(releases: list[dict]):  # type: ignore[no-untyped-def]
    def fetch(url: str, timeout: float) -> bytes:
        assert url == up.API_RELEASES
        return json.dumps(releases).encode()
    return fetch


def test_ordem_das_versoes_semver():
    assert up.is_newer("0.5.1", "0.5.0")
    assert up.is_newer("v0.6.0", "0.5.9")
    assert up.is_newer("0.5.0", "0.5.0-beta.1")              # estável > beta da mesma versão
    assert up.is_newer("0.5.0-beta.2", "0.5.0-beta.1")
    assert up.is_newer("0.5.0-beta.10", "0.5.0-beta.9")      # numérico, não alfabético
    assert up.is_newer("0.10.0", "0.9.0")
    assert not up.is_newer("0.5.0", "0.5.0")
    assert not up.is_newer("0.4.1", "0.5.0")
    assert up.is_prerelease("0.6.0-rc.1") and not up.is_prerelease("0.6.0")


def test_acha_a_estavel_mais_nova_e_ignora_beta_e_rascunho():
    rels = [_rel("v0.6.0-beta.1", prerelease=True), _rel("v0.5.1"), _rel("v0.7.0", draft=True), _rel("v0.5.0")]
    got = up.check_for_update("0.5.0", fetch=_fetch(rels))
    assert got is not None and got.version == "0.5.1" and not got.prerelease
    beta = up.check_for_update("0.5.0", include_prerelease=True, fetch=_fetch(rels))
    assert beta is not None and beta.version == "0.6.0-beta.1"
    assert up.check_for_update("0.5.1", fetch=_fetch(rels)) is None          # já atualizado
    assert up.check_for_update("0.9.0", fetch=_fetch(rels)) is None          # mais novo que o GitHub (dev)


def test_notas_sem_a_tabela_de_download():
    body = "## Baixar\n| a | b |\n\n## Novidades da 0.5.1\n\n### Adicionado\n- coisa nova\n"
    assert up.changes_text(body) == "### Adicionado\n- coisa nova"
    assert up.changes_text("- só isso") == "- só isso"


def test_escolhe_o_pacote_certo():
    rel = up.parse_releases([_rel("v0.5.1")])[0]
    assert up.pick_asset(rel, "installer", "win32").name.endswith("-windows-x64-instalador.exe")
    assert up.pick_asset(rel, "portable", "win32").name.endswith("-windows-x64.zip")
    assert up.pick_asset(rel, "portable", "linux").name.endswith("-linux-x64.tar.gz")


def test_tipo_de_instalacao(tmp_path):
    exe = tmp_path / "BrokCAM.exe"
    exe.write_bytes(b"")
    assert up.install_kind(str(exe), frozen=False) == "source"
    assert up.install_kind(str(exe), frozen=True, platform="win32") == "portable"
    (tmp_path / "unins000.exe").write_bytes(b"")
    assert up.install_kind(str(exe), frozen=True, platform="win32") == "installer"
    assert up.install_kind(str(exe), frozen=True, platform="linux") == "portable"


def test_confere_sha256(tmp_path):
    f = tmp_path / "BrokCAM-0.5.1-windows-x64-instalador.exe"
    f.write_bytes(b"instalador de mentira")
    good = hashlib.sha256(b"instalador de mentira").hexdigest()
    sums = f"{'0' * 64}  outro.zip\n{good}  {f.name}\n"
    assert up.verify_sha256(f, sums)
    assert not up.verify_sha256(f, sums.replace(good, "f" * 64))           # adulterado
    assert not up.verify_sha256(f, f"{good}  outro_nome.exe\n")            # sem linha do arquivo


def test_so_baixa_do_github(tmp_path):
    with pytest.raises(ValueError):
        up.download("https://exemplo.com/BrokCAM.exe", tmp_path / "x.exe")
    with pytest.raises(ValueError):
        up._get("http://github.com/x", 1.0)                                   # sem HTTPS


def test_comando_do_instalador_reabre_o_programa(tmp_path):
    cmd = up.installer_command(Path("C:/tmp/inst.exe"), tmp_path / "log.txt")
    assert cmd[0].endswith("inst.exe") and "/SILENT" in cmd and "/RELAUNCH=1" in cmd
    assert any(c.startswith("/LOG=") for c in cmd)
    iss = (Path(__file__).resolve().parents[1] / "installer" / "BrokCAM.iss").read_text(encoding="utf-8-sig")
    assert "Check: ShouldRelaunch" in iss and "{param:RELAUNCH|0}" in iss


def test_dialogo_e_menu(tmp_path, monkeypatch):
    import os
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    monkeypatch.setenv("BROKCAM_CONFIG_DIR", str(tmp_path))
    from PySide6.QtWidgets import QApplication, QPushButton
    QApplication.instance() or QApplication([])
    from brokcam.ui.updater import UpdateDialog
    rel = up.parse_releases([_rel("v9.9.0")])[0]
    d = UpdateDialog(rel, "installer")
    assert "Atualizar agora" in [b.text() for b in d.findChildren(QPushButton)]
    d2 = UpdateDialog(rel, "source")
    assert "Abrir página da versão" in [b.text() for b in d2.findChildren(QPushButton)]
    from brokcam.ui.main_window import MainWindow
    from brokcam.ui.settings import AppSettings
    w = MainWindow(AppSettings(tmp_path / "s.json"))
    try:
        assert w.a_updates.text().startswith("Procurar")
        w.updater._on_found(None, False)          # sem versão nova e automático: não abre nada
        assert not w.updater.busy
    finally:
        w.project.set_modified(False)
        w.machine.shutdown()
        w.close()
