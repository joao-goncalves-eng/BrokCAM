"""Controlador da Roland MDX-40A contra a máquina virtual (``SimMdxLink``)."""
from __future__ import annotations

import time

import numpy as np
import pytest

from brokcam.core.model import CutParams, Job, PathOp, Tool
from brokcam.gcode import generate_program
from brokcam.machine.hub import MachineHub
from brokcam.machine.mdx.controller import MdxController, MdxError
from brokcam.machine.mdx.link import explain_usb_error, is_mdx_port
from brokcam.machine.mdx.sim import SimMdxLink

SQUARE = np.array([[0, 0], [10, 0], [10, 10], [0, 0]], dtype=float)


def program() -> str:
    iso = Job("iso", 1, [PathOp("mill", Tool(0.2, "V-bit", 1, "vbit"), CutParams(), paths=[SQUARE], label="iso")])
    drill = Job("furos", 2, [PathOp("drill", Tool(0.8, "Broca", 2, "drill"), CutParams(cut_z=-1.8),
                                    points=np.array([[1, 1], [5, 5]], dtype=float))])
    return generate_program([iso, drill])


def wait_for(cond, timeout: float = 10.0) -> bool:  # type: ignore[no-untyped-def]
    t0 = time.time()
    while time.time() - t0 < timeout:
        if cond():
            return True
        time.sleep(0.02)
    return cond()


@pytest.fixture
def mdx():
    c = MdxController(poll_interval=0.05)
    events: dict[str, list] = {k: [] for k in ("state", "msg", "done", "progress", "error", "alarm",
                                                "conn", "line")}
    c.on_state_change = lambda o, n: events["state"].append(n)
    c.on_message = lambda t: events["msg"].append(t)
    c.on_stream_done = lambda ok: events["done"].append(ok)
    c.on_progress = lambda s, a, t: events["progress"].append((s, a, t))
    c.on_error = lambda *a: events["error"].append(a)
    c.on_alarm = lambda *a: events["alarm"].append(a)
    c.on_connection = lambda ok: events["conn"].append(ok)
    c.on_line = lambda d, t: events["line"].append(t)
    link = SimMdxLink(time_scale=0.0)
    c.connect("SIMULADOR-MDX", link=link)
    c.events, c.link = events, link  # type: ignore[attr-defined]
    yield c
    c.disconnect()


def test_connect_status_and_firmware(mdx):
    assert mdx.is_connected and mdx.connection_kind == "simulador"
    assert mdx.events["conn"] == [True]
    assert wait_for(lambda: mdx.state == "Idle")
    st = mdx.status
    assert st["mpos"] == (0.0, 0.0, 0.0)
    assert st["wco"] == (50.0, 50.0, -60.0)          # origem G54 do simulador
    assert st["wpos"] == (-50.0, -50.0, 60.0)
    assert mdx.firmware.label == "Roland MDX-40A"
    assert mdx.nc_ready and mdx.command_set_label == "NC Code"


def test_jog_and_work_zero(mdx):
    mdx.jog(1.0, 2.0, -1.0, 600)
    assert wait_for(lambda: mdx.status["mpos"] == (1.0, 2.0, -1.0))
    assert mdx.set_work_zero("XY")
    assert mdx.link.origins[3][:2] == [1.0, 2.0]
    assert mdx.link.origins[3][2] == -60.0            # Z não mexido
    assert wait_for(lambda: mdx.status["wpos"][:2] == (0.0, 0.0))
    mdx.adjust_work_z(0.1)                            # mais fundo = origem Z mais baixa
    assert abs(mdx.link.origins[3][2] - (-60.1)) < 1e-9


def test_stream_with_tool_change_pause(mdx):
    lines = program().splitlines()
    warnings = mdx.stream_program(lines)
    assert any("G94" in w for w in warnings)
    assert mdx.is_streaming
    assert wait_for(lambda: mdx.state == "Hold")
    assert mdx.events["msg"] and "Troque para T2" in mdx.events["msg"][-1]
    paused_at = mdx.last_stream_line
    assert 0 < paused_at < len(lines)
    assert not mdx.events["done"]
    mdx.resume()
    assert mdx.wait_stream(10)
    assert mdx.events["done"] == [True]
    nc = mdx.link.nc_log
    assert nc.count("%") == 2 and nc[-1] == "M02"
    assert mdx.events["progress"][-1] == (len(lines), len(lines), len(lines))
    assert wait_for(lambda: mdx.state == "Idle")


def test_refuses_in_rml_mode_and_can_switch():
    c = MdxController(poll_interval=0.05)
    link = SimMdxLink(command_set=0)
    msgs: list[str] = []
    c.on_message = msgs.append
    c.connect("SIMULADOR-MDX", link=link)
    try:
        assert not c.nc_ready and any("RML-1" in m for m in msgs)
        with pytest.raises(MdxError, match="RML-1"):
            c.stream_program(program())
        assert not link.nc_log                       # nada foi mandado
        assert c.set_nc_mode()
        assert c.nc_ready and link.config[1] == 1
    finally:
        c.disconnect()


def test_conversion_errors_block_sending(mdx):
    with pytest.raises(MdxError, match="G38.2"):
        mdx.stream_program(["G21", "G38.2 Z-5 F50", "M2"])
    assert not mdx.is_streaming and not mdx.link.nc_log


def test_firmware_error_reports_line_and_stops(mdx):
    mdx.link.fail_on = "Y10.0"
    lines = program().splitlines()
    mdx.stream_program(lines)
    assert mdx.wait_stream(10)
    assert mdx.events["done"] == [False]
    code, msg, line = mdx.events["error"][-1]
    assert code == 0x0707 and "carga excessiva" in msg.lower()
    assert "Y10" in lines[line - 1]
    assert wait_for(lambda: mdx.events["alarm"])
    assert wait_for(lambda: mdx.state == "Alarm")


def test_stop_aborts(mdx):
    mdx.link.time_scale = 1.0                        # movimentos "demoram"
    mdx.stream_program(program())
    time.sleep(0.2)
    mdx.stop()
    assert mdx.wait_stream(2)
    assert mdx.events["done"] == [False]
    assert any(w == 0x03f3 for w, _ in mdx.link.sets)          # parada de movimento
    assert mdx.link.spindle_rpm == 0
    assert not mdx.link.bracket_open


def test_z0_sensor_probe(mdx):
    z = mdx.probe_z(depth=10, feed=50)               # parâmetros GRBL ignorados
    assert z == -55.0 and mdx.link.origins[3][2] == -55.0
    mdx.link.sensor_connected = False
    with pytest.raises(MdxError, match="não está conectado"):
        mdx.probe_z()


def test_z0_sensor_probe_detects_unchanged_origin(mdx):
    """Se o firmware não gravar o Z0 no G54, o BrokCAM não pode dar o ciclo como certo."""
    mdx.link.origins[3][2] = -55.0          # já igual ao que o "sensor" do simulador mede
    with pytest.raises(MdxError, match="não mudou"):
        mdx.probe_z()


def test_unsupported_commands_explain(mdx):
    for fn in (mdx.home, mdx.unlock, lambda: mdx.send_command("G0 X0"), mdx.read_settings):
        with pytest.raises(MdxError):
            fn()
    with pytest.raises(MdxError):
        mdx.stream_program(program(), check=True)


def test_realtime_bytes_map_to_overrides(mdx):
    mdx.send_realtime(b"\x91")
    mdx.send_realtime(b"\x9B")
    assert mdx.link.feed_pct == 110 and mdx.link.spindle_pct == 90
    mdx.feed_override("reset")
    assert mdx.link.feed_pct == 100


def test_hub_selects_controller_by_port():
    hub = MachineHub()
    seen: list[bool] = []
    hub.on_connection = seen.append                  # repassado aos dois controladores
    assert hub.kind == "grbl"
    assert any(p == "SIMULADOR-MDX" for p, _ in hub.list_ports())
    hub.connect("SIMULADOR-MDX", 115200)
    try:
        assert hub.kind == "mdx" and hub.is_connected and seen == [True]
        assert hub.nc_ready                          # atributo do controlador ativo
        with pytest.raises(RuntimeError, match="Desconecte"):
            hub.connect("SIMULADOR")
    finally:
        hub.disconnect()
    hub.connect("SIMULADOR")
    try:
        assert hub.kind == "grbl" and hub.is_connected
    finally:
        hub.disconnect()


def test_port_names_and_usb_error_text(monkeypatch):
    assert is_mdx_port("USB:MDX-40A") and is_mdx_port("simulador-mdx")
    assert not is_mdx_port("COM19") and not is_mdx_port("SIMULADOR")
    monkeypatch.setattr("sys.platform", "win32")
    err = NotImplementedError("Operation not supported or unimplemented on this platform")
    assert "Zadig" in explain_usb_error(err)


def test_open_link_explains_roland_driver_on_windows(monkeypatch):
    """No Windows, com o driver usbprint da Roland, o pyusb levanta NotImplementedError."""
    from brokcam.machine.mdx import link as linkmod
    from brokcam.machine.mdx._rollingmill.usb import MdxUSB

    def boom(*_a, **_k):
        raise NotImplementedError("Operation not supported or unimplemented on this platform")

    monkeypatch.setattr("sys.platform", "win32")
    monkeypatch.setattr(linkmod, "usb_backend", lambda: object())
    monkeypatch.setattr(MdxUSB, "discover", classmethod(lambda cls, **k: boom()))
    with pytest.raises(linkmod.MdxConnectionError, match="Zadig"):
        linkmod.open_link()


def test_driver_hint_and_script_present():
    from brokcam.machine.mdx import link as linkmod
    msg = "Não foi possível abrir a MDX-40A: falta o driver WinUSB. " + linkmod.ZADIG_HELP
    assert linkmod.needs_driver(msg)
    assert not linkmod.needs_driver("A Roland MDX-40A não foi encontrada no USB.")
    script = linkmod.driver_script()
    assert script is not None and script.name == "instalar_driver_mdx.ps1"
    raw = script.read_bytes()
    assert raw.startswith(b"\xef\xbb\xbf")              # UTF-8 com BOM (PowerShell 5.1)
    assert b"VID_${VID}&PID_${PID_}" in raw and b"winusb.inf" in raw
