"""Contorno da área (Frame) e pausa instantânea: G-code, simuladores GRBL/MDX e interface."""
from __future__ import annotations

import math
import os
import sys
import tempfile
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
if sys.platform == "win32":
    os.environ.setdefault("QT_QPA_FONTDIR", r"C:\Windows\Fonts")
os.environ.setdefault("BROKCAM_CONFIG_DIR", tempfile.mkdtemp(prefix="brokcam-cfg-test-"))

import pytest  # noqa: E402

from brokcam.gcode import roland  # noqa: E402
from brokcam.gcode.frame import FRAME_GROUP, cut_bounds, frame_corners, frame_program, frame_summary  # noqa: E402

PROG = ["G21 G90", "G0 Z5", "G0 X-20 Y-20",          # rápidos fora da área não contam
        "M3 S10000", "G1 Z-0.05 F100", "G1 X10 Y5 F300", "G1 X40 Y5", "G1 X40 Y25",
        "G0 Z5", "G0 X0 Y0", "M5", "M2"]


def wait_for(cond, timeout: float = 10.0) -> bool:  # type: ignore[no-untyped-def]
    t0 = time.time()
    while time.time() - t0 < timeout:
        if cond():
            return True
        time.sleep(0.01)
    return bool(cond())


# =========================================================================== G-code
def test_cut_bounds_ignores_rapids():
    assert cut_bounds(PROG) == pytest.approx((-20, -20, 40, 25))   # o G1 Z-0.05 desce em X-20 Y-20
    prog = [ln for ln in PROG if ln != "G1 Z-0.05 F100"]
    assert cut_bounds(prog) == pytest.approx((-20, -20, 40, 25))   # o 1º G1 parte de X-20 Y-20
    assert cut_bounds(["G0 X10", "G0 Y10"]) is None
    assert cut_bounds("") is None
    assert cut_bounds(["G1 X10 Y10 F100", "G1 X20 Y12"]) == pytest.approx((0, 0, 20, 12))


def test_frame_program_grbl():
    res = frame_program((0, 0, 30, 20), {"margin": 0.5, "corner_dwell": 0.5, "feed": 1000})
    assert res.rect == pytest.approx((-0.5, -0.5, 30.5, 20.5))
    assert (res.width, res.height) == pytest.approx((31, 21))
    ln = res.lines
    assert "M5" in ln and "M3" not in " ".join(ln)                  # spindle desligado
    iz = ln.index("G0 Z3")
    assert iz < ln.index("G0 X-0.5 Y-0.5")                          # sobe antes de andar
    cuts = [x for x in ln if x.startswith("G1")]
    assert cuts[0] == "G1 X30.5 Y-0.5 F1000"                         # F1000 (não F1)
    assert cuts[1:] == ["G1 X30.5 Y20.5", "G1 X-0.5 Y20.5", "G1 X-0.5 Y-0.5"]
    assert ln.count("G4 P0.5") == 5 and ln[-1] == "M2"
    assert frame_summary(res) == "31,00 × 21,00 mm (X -0,50…30,50 · Y -0,50…20,50)"


def test_frame_options_and_errors():
    res = frame_program((0, 0, 10, 10), {"loops": 2, "corner_dwell": 0})
    assert sum(x.startswith("G1") for x in res.lines) == 8 and not any(x.startswith("G4") for x in res.lines)
    with pytest.raises(ValueError):
        frame_program((5, 5, 5, 5))
    with pytest.raises(ValueError):
        frame_corners((10, 0, 0, 10))
    assert FRAME_GROUP.validate({"z_safe": 0})["z_safe"] == 0.5     # nunca encosta na placa


def test_frame_program_mdx_converts():
    # sem spindle: G0 (G1 com spindle desligado para a MDX-40A com erro)
    res = frame_program((0, 0, 30, 20), {}, "mdx")
    assert not any(x.startswith("G1") for x in res.lines)
    prog = roland.convert(res.lines)
    assert prog.ok and not prog.errors
    nc = [x.text for s in prog.segments for x in s.lines]
    assert "G00 X30.0 Y0.0" in nc and "G04 P500" in nc and nc[-1] == "M02"
    # com spindle: G1 no avanço escolhido
    res = frame_program((0, 0, 30, 20), {"spindle": True, "spindle_rpm": 8000, "feed": 900}, "mdx")
    prog = roland.convert(res.lines)
    nc = [x.text for s in prog.segments for x in s.lines]
    assert prog.ok and "S8000 M03" in nc and "G01 X30.0 Y0.0 F900.0" in nc and "M05" in nc


# =========================================================================== GRBL (DLC32)
@pytest.fixture
def grbl():
    from brokcam.machine import GrblController, GrblSimulator
    made = []

    def make(speed=math.inf):
        sim = GrblSimulator(speed=speed)
        ctl = GrblController(status_interval=0.05)
        ctl.connect("SIMULADOR", transport=sim)
        made.append(ctl)
        return ctl, sim
    yield make
    for c in made:
        c.disconnect()


def test_frame_runs_on_grbl(grbl):
    ctl, sim = grbl()
    done: list[bool] = []
    ctl.on_stream_done = done.append
    res = frame_program((0, 0, 30, 20), {"corner_dwell": 0})
    ctl.stream_program(res.lines)
    assert wait_for(lambda: done == [True])
    ex = [x for x in sim.executed_lines if not x.startswith("$")]
    assert "G1 X30 Y0 F1000" in ex and ex[-1] == "M2"
    assert sim.mpos[2] == pytest.approx(3.0)                         # terminou no Z seguro


def test_grbl_pause_is_instant_and_resumes_without_error(grbl):
    """O feed hold ('!') para NO MEIO do lado; o '~' continua do mesmo ponto, sem alarme."""
    ctl, sim = grbl(speed=1.0)
    done: list[bool] = []
    alarms: list[int] = []
    ctl.on_stream_done = done.append
    ctl.on_alarm = lambda c, m: alarms.append(c)
    res = frame_program((0, 0, 200, 20), {"corner_dwell": 0, "feed": 3000})
    ctl.stream_program(res.lines)
    assert wait_for(lambda: sim.state == "Run" and 5 < sim.mpos[0] < 150, 15)
    ctl.pause()
    assert wait_for(lambda: ctl.state == "Hold:0", 5)
    x_hold = sim.mpos[0]
    assert 5 < x_hold < 195                                          # parou no meio do lado X0→X200
    time.sleep(0.3)
    assert sim.mpos[0] == pytest.approx(x_hold)                      # continua parado
    sim.speed = math.inf
    ctl.resume()
    assert wait_for(lambda: done == [True], 15)
    assert alarms == []


# =========================================================================== Roland MDX-40A
@pytest.fixture
def mdx():
    from brokcam.machine.mdx.controller import MdxController
    from brokcam.machine.mdx.sim import SimMdxLink
    c = MdxController(poll_interval=0.05)
    ev: dict[str, list] = {"done": [], "error": [], "line": []}
    c.on_stream_done = lambda ok: ev["done"].append(ok)
    c.on_error = lambda *a: ev["error"].append(a)
    c.on_line = lambda d, t: ev["line"].append(t)
    link = SimMdxLink(time_scale=0.0)
    c.connect("SIMULADOR-MDX", link=link)
    c.ev, c.link = ev, link  # type: ignore[attr-defined]
    yield c
    c.disconnect()


def test_frame_runs_on_mdx(mdx):
    res = frame_program((0, 0, 30, 20), {"corner_dwell": 0}, "mdx")
    mdx.stream_program(res.lines)
    assert mdx.wait_stream(10) and mdx.ev["done"] == [True]
    assert "G00 X30.0 Y20.0" in mdx.link.nc_log and mdx.link.nc_log[-1] == "M02"


def _long_mdx_program() -> list[str]:
    return frame_program((0, 0, 60, 40), {"corner_dwell": 0, "spindle": True, "feed": 600}, "mdx").lines


def test_mdx_default_pause_waits_for_block(mdx):
    from brokcam.machine.mdx.controller import PAUSE_WVALUE
    mdx.link.time_scale = 1.0
    mdx.stream_program(_long_mdx_program())
    assert wait_for(lambda: mdx.link.moving, 5)
    mdx.pause()
    assert not any(w == PAUSE_WVALUE for w, _ in mdx.link.sets)      # sem o comando experimental
    assert any("termina o bloco" in t for t in mdx.ev["line"])
    mdx.stop()
    assert mdx.wait_stream(5)


def test_mdx_instant_pause_and_resume(mdx):
    from brokcam.machine.mdx.controller import PAUSE_WVALUE, RESUME_WVALUE
    mdx.instant_pause = True
    mdx.link.time_scale = 1.0
    mdx.stream_program(_long_mdx_program())
    assert wait_for(lambda: mdx.link.moving, 5)
    mdx.pause()
    assert any(w == PAUSE_WVALUE for w, _ in mdx.link.sets)
    assert not mdx.link.moving                                       # parou no meio do bloco
    assert wait_for(lambda: mdx.state == "Hold", 5)
    mdx.link.time_scale = 0.0
    mdx.resume()
    assert any(w == RESUME_WVALUE for w, _ in mdx.link.sets)
    assert mdx.wait_stream(15) and mdx.ev["done"] == [True]
    assert mdx.ev["error"] == []


def test_mdx_instant_pause_origin_guard(mdx):
    """Se o comando experimental mexer na origem G54, a máquina para e a opção é desligada."""
    from brokcam.machine.mdx.controller import PAUSE_WVALUE
    link = mdx.link
    orig_set = link.vend_set

    def evil_set(w, data=b""):  # type: ignore[no-untyped-def]
        orig_set(w, data)
        if w == PAUSE_WVALUE:
            link.origins[3][0] += 12.5                               # "gravou" a origem
    link.vend_set = evil_set
    mdx.instant_pause = True
    link.time_scale = 1.0
    mdx.stream_program(_long_mdx_program())
    assert wait_for(lambda: link.moving, 5)
    mdx.pause()
    assert mdx.wait_stream(5) and mdx.ev["done"] == [False]
    assert mdx.instant_pause is False
    assert mdx.ev["error"] and "origem G54 mudou" in mdx.ev["error"][-1][1]
    assert any(w == 0x03f3 for w, _ in link.sets)                    # parada de movimento


# =========================================================================== interface
@pytest.fixture(scope="module")
def qapp():
    from brokcam.app import create_app
    from brokcam.ui import theme
    app = create_app([])
    theme.manager().configure(mode="dark", high_contrast=False)
    yield app


def qwait_until(cond, timeout: float = 15.0) -> bool:  # type: ignore[no-untyped-def]
    from PySide6.QtCore import QEventLoop, QTimer
    t0 = time.time()
    while time.time() - t0 < timeout:
        if cond():
            return True
        loop = QEventLoop()
        QTimer.singleShot(20, loop.quit)
        loop.exec()
    return bool(cond())


def test_ui_frame_and_stop_like_vpanel(qapp, monkeypatch):
    from PySide6.QtWidgets import QDialog, QMessageBox
    from brokcam.machine import GrblController, GrblSimulator
    from brokcam.ui.machine_panel import MachinePanel
    ctrl = GrblController(status_interval=0.05)
    sim = GrblSimulator(speed=math.inf)
    panel = MachinePanel(controller=ctrl, confirm_send=False, split=True)
    panel.get_board_bounds = lambda: (0.0, 0.0, 25.0, 15.0)
    try:
        ctrl.connect("SIMULADOR", transport=sim)
        assert qwait_until(lambda: panel.connected and panel.state == "Idle", 10)
        assert panel.frame_btn.isEnabled()
        # --- Frame pelo contorno da placa (sem programa carregado)
        monkeypatch.setattr(QDialog, "exec", lambda self: QDialog.DialogCode.Accepted)
        panel._frame_values["source"] = "board"
        panel._frame_values["corner_dwell"] = 0.0
        panel.run_frame()
        assert panel._frame_active or not panel.streaming
        assert qwait_until(lambda: not panel.streaming, 15)
        assert "Contorno (Frame) concluído." in panel.console.toPlainText()
        ex = [x for x in sim.executed_lines if not x.startswith("$")]
        assert "G1 X25 Y0 F1000" in ex
        assert "Nenhum programa carregado" in panel.prog_label.text()
        # --- Parar pausa na hora; "Continuar" retoma sem erro
        sim.speed = 1.0
        panel.load_program("\n".join(["G21 G90", "G1 F600", "G1 X40", "G1 Y20", "G1 X0"]), "teste")
        asked: list[str] = []

        def answer_continue(box):  # type: ignore[no-untyped-def]
            asked.append(ctrl.state)
            assert qwait_until(lambda: ctrl.state.startswith("Hold"), 5)   # já pausou ANTES da resposta
            return QMessageBox.StandardButton.No
        monkeypatch.setattr(QMessageBox, "exec", answer_continue)
        panel.start_program()
        assert qwait_until(lambda: sim.state == "Run" and sim.mpos[0] > 1, 10)
        panel.stop_program()
        assert asked and panel.streaming and not panel.paused
        assert "Interrupção cancelada" in panel.console.toPlainText()
        assert qwait_until(lambda: ctrl.state == "Run", 5)                 # retomou
        # --- "Parar o trabalho" encerra sem alarme
        alarms: list[int] = []
        panel.bridge.alarm.connect(lambda c, m: alarms.append(c))
        monkeypatch.setattr(QMessageBox, "exec", lambda self: QMessageBox.StandardButton.Yes)
        panel.stop_program()
        assert not panel.streaming
        assert qwait_until(lambda: panel.state == "Idle", 10)
        assert alarms == []
    finally:
        panel.shutdown()
        panel.deleteLater()
