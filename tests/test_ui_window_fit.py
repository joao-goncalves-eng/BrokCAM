"""Janela em telas pequenas/escaladas, painéis redimensionáveis, menu Janelas e projetos
que abrem sem os arquivos de origem (cópia embutida no .bcam)."""
from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
if sys.platform == "win32":
    os.environ.setdefault("QT_QPA_FONTDIR", r"C:\Windows\Fonts")
os.environ.setdefault("BROKCAM_CONFIG_DIR", tempfile.mkdtemp(prefix="brokcam-cfg-test-"))

import pytest  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "tests" / "data"

from PySide6.QtCore import QEventLoop, QRect, Qt, QTimer  # noqa: E402

# geometria salva pela versão anterior numa tela 1920×1080 a 125 % (1536×864 lógicos), maximizada
OLD_GEOMETRY = "AdnQywADAAAAAAAA////+QAABf8AAAN0AAAALwAAAE4AAAXOAAADmwAAAAACAAAABgAAAAAAAAAAFwAABf8AAAN0"


@pytest.fixture(scope="module")
def qapp():
    from brokcam.app import create_app
    from brokcam.ui import theme
    app = create_app([])
    theme.manager().configure(mode="dark", high_contrast=False)
    yield app


def wait(ms: int) -> None:
    loop = QEventLoop()
    QTimer.singleShot(ms, loop.quit)
    loop.exec()


def wait_until(cond, timeout: float = 30.0) -> bool:  # type: ignore[no-untyped-def]
    t0 = time.time()
    while time.time() - t0 < timeout:
        if cond():
            return True
        wait(20)
    return bool(cond())


def make_win(tmp_path):  # type: ignore[no-untyped-def]
    from brokcam.ui.main_window import MainWindow
    from brokcam.ui.settings import AppSettings
    return MainWindow(AppSettings(tmp_path / "s.json"))


def close_win(w) -> None:  # type: ignore[no-untyped-def]
    w.project.set_modified(False)
    w.machine.shutdown()
    w.close()
    w.deleteLater()
    wait(10)


# --------------------------------------------------------------------------- geometria
def test_initial_geometry_formats(qapp):
    from brokcam.ui.main_window import fit_rect, initial_geometry
    rect, maxed = initial_geometry({"geometry": OLD_GEOMETRY})
    assert (rect.x(), rect.y(), rect.width(), rect.height()) == (47, 78, 1440, 846) and maxed is True
    rect, maxed = initial_geometry({"normal": [10, 20, 800, 600], "maximized": False})
    assert rect == QRect(10, 20, 800, 600) and maxed is False
    assert initial_geometry({}) == (None, None)
    # a janela antiga (1440×846 começando em y=78) não cabia na área útil de 1536×816
    fitted = fit_rect(QRect(47, 78, 1440, 846), QRect(0, 0, 1536, 816))
    assert QRect(0, 0, 1536, 816).contains(fitted) and fitted.height() == 816


def test_window_fits_small_scaled_screen(qapp, tmp_path):
    """Mínimos somados (faixa + painéis + boas-vindas) precisam caber em 1366×728 (notebook)."""
    w = make_win(tmp_path)
    try:
        w.resize(1366, 728)
        w.show()
        wait(100)
        for ws in ("prepare", "machine"):
            w.set_workspace(ws)
            wait(100)
            m = w.minimumSizeHint()
            assert m.width() <= 1000 and m.height() <= 600, (ws, m)
        # o rodapé cresce bem além dos ~290 px de antes numa tela 1536×816
        w.resize(1536, 785)
        wait(100)
        w.resizeDocks([w.dock_program], [700], Qt.Orientation.Vertical)
        wait(100)
        assert w.dock_program.height() > 420
    finally:
        close_win(w)


def test_show_initial_respects_screen(qapp, tmp_path):
    w = make_win(tmp_path)
    try:
        w._initial_geometry = (QRect(47, 78, 5000, 4000), False)      # maior que qualquer tela
        w.show_initial()
        wait(50)
        avail = w.screen().availableGeometry()
        assert w.width() <= avail.width() and w.height() <= avail.height()
    finally:
        close_win(w)
    w = make_win(tmp_path)
    try:
        w._initial_geometry = (None, None)                             # 1ª vez numa tela pequena
        w.show_initial()
        wait(50)
        assert w.isMaximized() or w.windowState() & Qt.WindowState.WindowMaximized
        saved = w._window_layout_settings()
        assert saved["maximized"] is True and len(saved["normal"]) == 4 and "geometry" not in saved
    finally:
        close_win(w)


# --------------------------------------------------------------------------- menu Janelas
def test_windows_menu_opens_any_panel(qapp, tmp_path):
    w = make_win(tmp_path)
    try:
        w.resize(1500, 860)
        w.show()
        wait(50)
        titles = [a.text().replace("&", "") for a in w.menuBar().actions()]
        assert "Janelas" in titles
        w._sync_dock_actions()
        act = w.dock_actions[w.dock_console]
        assert act.isEnabled() and not act.isChecked()        # no Preparar: desmarcado, mas habilitado
        act.setChecked(True)                                    # abre → troca para o espaço Máquina
        wait(50)
        assert w._workspace == "machine" and w.dock_console.isVisible()
        w._sync_dock_actions()                                  # (o menu faz isso ao abrir)
        assert not w.dock_actions[w.dock_project].isChecked()
        w.dock_actions[w.dock_project].setChecked(True)         # Projeto no espaço Máquina: encaixado
        wait(50)
        assert w.dock_project.isVisible() and not w.dock_project.isFloating()
        assert w.dockWidgetArea(w.dock_project) == Qt.DockWidgetArea.LeftDockWidgetArea
        w.dock_actions[w.dock_project].setChecked(False)
        wait(20)
        assert not w.dock_project.isVisible()
    finally:
        close_win(w)


def test_gcode_panel_compacts_when_narrow(qapp):
    from PySide6.QtWidgets import QToolButton
    from brokcam.ui.gcode_editor import GcodePanel
    p = GcodePanel()
    p.resize(900, 200)
    p.show()
    wait(30)
    assert p.open_btn.toolButtonStyle() == Qt.ToolButtonStyle.ToolButtonTextBesideIcon
    assert p.minimumSizeHint().width() < 300
    p.resize(320, 200)
    wait(30)
    assert p.open_btn.toolButtonStyle() == Qt.ToolButtonStyle.ToolButtonIconOnly
    assert isinstance(p.open_btn, QToolButton)
    p.close()


# --------------------------------------------------------------------------- projeto sem os arquivos
def test_project_opens_without_source_files(qapp, tmp_path, monkeypatch):
    from PySide6.QtWidgets import QFileDialog, QMessageBox
    warnings: list = []
    monkeypatch.setattr(QMessageBox, "warning", staticmethod(lambda *a, **k: warnings.append(a[1:3])))
    proj = tmp_path / "proj"
    proj.mkdir()
    files = []
    for f in sorted(DATA.glob("board-*")):
        shutil.copy(f, proj)
        files.append(str(proj / f.name))
    w = make_win(tmp_path)
    try:
        w.show()
        w.open_files(files)
        assert wait_until(lambda: len(w.project.layers) >= 5 and not w.runner.busy(), 60)
        n = len(w.project.layers)
        bcam = proj / "placa.bcam"
        assert w._write_project(str(bcam))
        data = json.loads(bcam.read_text(encoding="utf-8"))
        assert all("embedded" in lay for lay in data["layers"])
        # o .bcam copiado sozinho para outra pasta (backup) e os arquivos movidos
        solo = tmp_path / "backup"
        solo.mkdir()
        shutil.copy(bcam, solo)
        moved = tmp_path / "outro" / "gerbers"
        shutil.copytree(proj, moved)
        shutil.rmtree(proj)
        w.project.set_modified(False)
        w.open_project(str(solo / "placa.bcam"))
        assert wait_until(lambda: len(w.project.layers) == n and not w.runner.busy(), 60)
        assert w.stack.currentWidget() is w.canvas and warnings == []
        assert w.project_panel.tree.topLevelItemCount() > 0
        # formato antigo (sem cópia): pergunta a pasta e acha pelo nome do arquivo
        for lay in data["layers"]:
            lay.pop("embedded", None)
        old = solo / "antigo.bcam"
        old.write_text(json.dumps(data), encoding="utf-8")
        monkeypatch.setattr(QMessageBox, "exec", lambda self: QMessageBox.StandardButton.Open)
        monkeypatch.setattr(QFileDialog, "getExistingDirectory", staticmethod(lambda *a, **k: str(tmp_path / "outro")))
        w.project.set_modified(False)
        w.open_project(str(old))
        assert wait_until(lambda: len(w.project.layers) == n and not w.runner.busy(), 60)
        assert all(Path(e.layer.source_path).parent == moved for e in w.project.layers)
        assert w.project.modified                    # salvar grava os caminhos novos
    finally:
        close_win(w)


# --------------------------------------------------------------------------- Simular / Pausar
def test_simulate_button_toggles(qapp, tmp_path):
    w = make_win(tmp_path)
    try:
        w.resize(1500, 860)
        w.show()
        w.open_example()
        assert wait_until(lambda: len(w.project.layers) > 0 and not w.runner.busy(), 60)
        top = next(e for e in w.project.layers if e.role == "top_copper")
        w.project_panel.select("layer", top.id)
        wait(20)
        w.props._primary_clicked()                         # gera o isolamento
        assert wait_until(lambda: w.project.jobs and not w.runner.busy(), 60)
        job = w.project.jobs[-1]
        w.project_panel.select("job", job.id)
        wait(20)
        a = w.a_simulate
        assert a.isEnabled() and a.iconText() == "Simular"
        a.trigger()                                         # inicia
        assert w.canvas.sim is not None and w.canvas.sim_running
        assert a.iconText() == "Pausar"
        a.trigger()                                         # pausa
        assert not w.canvas.sim_running and a.iconText() == "Continuar"
        t = w.canvas.sim_t
        wait(150)
        assert w.canvas.sim_t == t                          # parado de verdade
        a.trigger()                                         # continua
        assert w.canvas.sim_running and a.iconText() == "Pausar"
        w.canvas.sim_seek(w.canvas.sim.total)
        w.canvas._sim_tick()                                # chegou ao fim
        assert not w.canvas.sim_running and a.iconText() == "Simular"
        a.trigger()                                         # recomeça do início
        assert w.canvas.sim_running and w.canvas.sim_t < w.canvas.sim.total
        w.canvas.sim_stop()                                 # ✕ / Esc
        assert a.iconText() == "Simular"
    finally:
        close_win(w)


def test_frame_shortcut_opens_machine_workspace(qapp, tmp_path, monkeypatch):
    from PySide6.QtWidgets import QMessageBox
    shown: list = []
    monkeypatch.setattr(QMessageBox, "information", staticmethod(lambda *a, **k: shown.append(a[1])))
    w = make_win(tmp_path)
    try:
        w.show()
        assert w.a_frame.iconText() == "Frame"
        w.a_frame.trigger()                                 # desconectado: abre o Máquina e explica
        assert w._workspace == "machine" and w.dock_jog.isVisible() and shown == ["Frame"]
    finally:
        close_win(w)
