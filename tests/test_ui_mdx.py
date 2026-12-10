"""Interface com a Roland MDX-40A (simulador ``SIMULADOR-MDX``), offscreen."""
from __future__ import annotations

import os
import sys
import tempfile
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
if sys.platform == "win32":
    os.environ.setdefault("QT_QPA_FONTDIR", r"C:\Windows\Fonts")
os.environ.setdefault("BROKCAM_CONFIG_DIR", tempfile.mkdtemp(prefix="brokcam-cfg-test-"))

import numpy as np  # noqa: E402
import pytest  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from PySide6.QtCore import QEventLoop, QTimer  # noqa: E402

SHOTS = ROOT / "docs" / "screenshots"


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


def wait_until(cond, timeout: float = 15.0) -> bool:  # type: ignore[no-untyped-def]
    t0 = time.time()
    while time.time() - t0 < timeout:
        if cond():
            return True
        wait(20)
    return cond()


def _program() -> str:
    from brokcam.core.model import CutParams, Job, PathOp, Tool
    from brokcam.gcode import generate_program
    sq = np.array([[0, 0], [10, 0], [10, 10], [0, 0]], dtype=float)
    iso = Job("iso", 1, [PathOp("mill", Tool(0.2, "V-bit", 1, "vbit"), CutParams(), paths=[sq], label="iso")])
    drill = Job("furos", 2, [PathOp("drill", Tool(0.8, "Broca", 2, "drill"), CutParams(cut_z=-1.8),
                                    points=np.array([[1, 1], [5, 5]], dtype=float))])
    return generate_program([iso, drill])


def test_machine_panel_adapts_to_mdx(qapp):
    from brokcam.machine.hub import MachineHub
    from brokcam.machine.mdx.controller import MdxController
    from brokcam.ui.machine_config import MachineConfigPanel
    from brokcam.ui.machine_panel import MachinePanel
    hub = MachineHub(mdx=MdxController(poll_interval=0.05))
    panel = MachinePanel(controller=hub, confirm_send=False)
    cfg = MachineConfigPanel(panel.bridge)
    panel.resize(1300, 640)
    panel.show()
    cfg.resize(900, 560)
    cfg.show()
    try:
        ports = [panel.port.itemText(i) for i in range(panel.port.count())]
        assert "SIMULADOR-MDX" in ports and "SIMULADOR" in ports
        panel.port.setCurrentText("SIMULADOR-MDX")
        assert not panel.baud.isEnabled()                  # USB: sem baud
        panel.toggle_connection()
        assert wait_until(lambda: panel.connected, 10)
        assert panel.is_mdx()
        assert panel.home_btn.text() == "&Vista" and panel.probe_btn.text() == "Sensor Z0…"
        assert not panel.read_settings_btn.isEnabled() and not panel.cmd.isEnabled()
        assert wait_until(lambda: panel.dro_w[0].text() != "—", 5)
        assert wait_until(lambda: cfg.mdx_page.isVisible() and not cfg.tabs.isVisible(), 5)
        assert wait_until(lambda: cfg.mdx_vals["mode"].text().startswith("NC Code"), 5)
        assert cfg.fw_title.text() == "Roland MDX-40A"

        text = _program()
        panel.load_program(text, "teste")
        panel.start_program()
        assert wait_until(lambda: panel.paused and panel.banner.isVisible(), 15)
        assert "Troque para T2" in panel.console.toPlainText()
        assert panel.state == "Hold"
        SHOTS.mkdir(parents=True, exist_ok=True)
        panel.grab().save(str(SHOTS / "machine_mdx_dark.png"))
        cfg.grab().save(str(SHOTS / "machine_config_mdx_dark.png"))
        panel.toggle_pause()                               # Retomar = próxima parte
        assert wait_until(lambda: not panel.streaming, 30)
        assert "Programa concluído." in panel.console.toPlainText()
    finally:
        panel.shutdown()
        panel.close()
        cfg.close()
    assert wait_until(lambda: not panel.connected, 5)
    assert panel.home_btn.text() == "&Home"                # volta aos rótulos do GRBL
