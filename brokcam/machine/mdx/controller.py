"""Controlador da Roland MDX-40A com a mesma interface do ``GrblController``.

A interface (``MachinePanel``) conversa com o controlador por nomes de método e callbacks
(``on_status``, ``on_line``, ``on_progress``…). Este módulo oferece esses mesmos nomes para
a MDX-40A, usando por baixo o RollingMill (protocolo USB, ``_rollingmill/``):

* status a cada 200 ms (posição de máquina, zero de trabalho G54, spindle, flags);
* jog, ir para coordenadas, zerar X/Y/Z (grava a origem G54 da máquina), spindle,
  overrides de avanço e spindle (10–200 %), parar;
* envio de programa: o G-code GRBL do BrokCAM é convertido (``brokcam.gcode.roland``) e
  enviado bloco a bloco pelo USB, conferindo o contador de bytes processados do firmware;
  as pausas M0 viram segmentos separados (ver ``roland.py``);
* sensor Z0 da Roland no lugar da sonda G38.2.

Estados expostos como os do GRBL (``Idle``, ``Run``, ``Jog``, ``Hold``, ``Alarm``, ``Door``,
``Home``) para reaproveitar a interface. Não existem na MDX: configurações ``$$``, homing
pelo USB (a máquina se referencia sozinha ao ligar), desbloqueio (erros são liberados no
painel da máquina), console de comandos avulsos, modo verificação e mapa de altura.

Módulo puro (sem Qt). Callbacks são chamados da thread do controlador.
"""
from __future__ import annotations

import logging
import threading
import time
from typing import Any, Callable, Iterable

from brokcam.gcode import roland
from brokcam.machine.firmware import FirmwareInfo
from brokcam.machine.mdx.link import MDX_SIM_PORT, find_devices, open_link

log = logging.getLogger(__name__)

__all__ = ["MdxController", "MdxError", "ERROR_TEXTS", "WCS_SLOT", "PAUSE_WVALUE", "RESUME_WVALUE"]

Callback = Callable[..., None] | None

#: Slot do RollingMill usado como zero de trabalho do BrokCAM: 3 = G54.
WCS_SLOT = 3

#: Pausa/retomada do NC no MEIO do bloco, como o botão Pause do VPanel. Os códigos vêm da tabela
#: "Uncertain/Unknown" do RollingMill (``docs/usb-protocol.md``: ``0x03f0`` = "NC code execution -
#: Pause", ``0x03f1`` = "Resume"), ainda NÃO confirmados numa máquina real. Por isso só são usados
#: com ``MdxController.instant_pause = True`` (opção experimental da interface, desligada por
#: padrão) e com a proteção de origem descrita em :meth:`MdxController.pause`.
PAUSE_WVALUE = 0x03f0
RESUME_WVALUE = 0x03f1

#: Erros do firmware (GET 0x2100), traduzidos da tabela de mensagens do VPanel.
ERROR_TEXTS: dict[int, str] = {
    0x004: "O conector do eixo rotativo está solto.",
    0x005: "Erro desconhecido no firmware de controle do spindle.",
    0x105: "O motor do spindle não está conectado.",
    0x107: "Chave de limite do eixo X não encontrada.",
    0x109: "A tampa foi aberta durante a operação.",
    0x207: "Chave de limite do eixo Y não encontrada.",
    0x208: "Não foi possível acessar a memória NVRAM.",
    0x305: "O circuito de controle do spindle está superaquecido.",
    0x307: "Chave de limite do eixo Z não encontrada.",
    0x405: "O motor do spindle está superaquecido.",
    0x407: "Chave de limite do eixo A não encontrada.",
    0x408: "Não foi possível acessar a memória NVRAM.",
    0x605: "Corrente excessiva no motor do spindle.",
    0x707: "Carga excessiva no motor Z (a fresa pode ter encostado com força na peça).",
    0xb05: "Erro de comunicação no firmware de controle do spindle.",
    0xd05: "O spindle não pode girar: tensão de alimentação baixa.",
}


class MdxError(RuntimeError):
    """Comando recusado ou falha de comunicação com a MDX-40A (mensagem em PT-BR)."""

    def __init__(self, message: str, code: int | None = None) -> None:
        super().__init__(message)
        self.code = code


def error_text(code: int | None) -> str:
    if code is None:
        return "Erro da máquina (código não lido)."
    return f"{ERROR_TEXTS.get(code, 'Erro da máquina')} (código 0x{code:04x})"


class MdxController:
    """Controla uma Roland MDX-40A pelo USB (ou o simulador ``SIMULADOR-MDX``)."""

    kind = "mdx"
    RPM_MIN = roland.RPM_MIN
    RPM_MAX = roland.RPM_MAX
    JOG_FEED_MIN = 6.0
    JOG_FEED_MAX = 3000.0

    def __init__(self, poll_interval: float = 0.2, stream_tick: float = 0.01) -> None:
        """``stream_tick``: intervalo entre consultas do contador NC durante o envio (10 ms =
        até ~100 blocos/s sem bombardear o firmware com transferências USB)."""
        self.poll_interval = poll_interval
        self.stream_tick = stream_tick
        self.on_status: Callback = None
        self.on_line: Callback = None
        self.on_progress: Callback = None
        self.on_alarm: Callback = None
        self.on_error: Callback = None
        self.on_state_change: Callback = None
        self.on_connection: Callback = None
        self.on_stream_done: Callback = None
        self.on_message: Callback = None
        self.echo_stream = False
        self._io = threading.RLock()          # todo acesso ao USB passa por aqui
        self._m: Any = None
        self._link: Any = None
        self._probe: Any = None
        self._thread: threading.Thread | None = None
        self._running = False
        self.port = ""
        self.state = ""
        self.status: dict[str, Any] | None = None
        self.wco: tuple[float, float, float] | None = None
        self.settings: dict[int, float] = {}     # a MDX não tem $$ (verificação de curso desligada)
        self.firmware = FirmwareInfo(kind="roland_mdx40a", machine="Roland MDX-40A")
        self.last_stream_line = 0
        self._raw_state: Any = None
        self._last_error = False
        self._none_polls = 0
        self._motion_seen_at = 0.0
        #: pausa no meio do bloco (experimental, ver :data:`PAUSE_WVALUE`); com ``False`` a pausa
        #: só para de mandar blocos e a máquina termina o bloco que já recebeu
        self.instant_pause = False
        self._reset_stream()

    def _reset_stream(self) -> None:
        self._prog: roland.RolandProgram | None = None
        self._seg_idx = 0
        self._job: Any = None
        self._phase = ""                 # "" | feeding | draining | pause
        self._phase_since = 0.0
        self._user_paused = False
        self._instant_paused = False
        self._origin_at_pause: tuple[float, ...] | None = None
        self._streaming = False
        self._stream_total = 0
        self._stream_base = 0
        self._last_progress_t = 0.0
        self._stream_done = threading.Event()
        self._stream_done.set()

    # ================================================================== propriedades
    @property
    def is_connected(self) -> bool:
        return self._running and self._m is not None

    @property
    def is_streaming(self) -> bool:
        return self._streaming

    @property
    def connection_kind(self) -> str:
        if not self.is_connected:
            return ""
        return "simulador" if self.port.upper().startswith(MDX_SIM_PORT) else "usb"

    @property
    def command_set(self) -> int | None:
        """0 = RML-1, 1 = NC Code, 2 = automático (lido da máquina ao conectar)."""
        return None if self._m is None else self._m.command_set

    @property
    def command_set_label(self) -> str:
        return {0: "RML-1", 1: "NC Code", 2: "Automático (RML-1/NC Code)"}.get(
            self.command_set if self.command_set is not None else -1, "desconhecido")

    @property
    def nc_ready(self) -> bool:
        """``True`` se a máquina aceita NC Code (modo NC ou automático)."""
        return self.command_set in (1, 2)

    @property
    def z0_sensor_thickness(self) -> float | None:
        return None if self._m is None else self._m.z0_sensor_thickness_mm

    @staticmethod
    def list_ports() -> list[tuple[str, str]]:
        return find_devices() + [(MDX_SIM_PORT, "Roland MDX-40A virtual (simulador)")]

    # ================================================================== conexão
    def connect(self, port: str, baud: int = 0, link: Any = None, **_: Any) -> None:
        """Abre a MDX-40A (``USB:MDX-40A``) ou o simulador (``SIMULADOR-MDX``).

        ``baud`` é ignorado (USB). Levanta ``MdxConnectionError``/``MdxError`` com
        instruções em PT-BR se não conseguir.
        """
        if self.is_connected:
            raise MdxError("Já conectado.")
        from brokcam.machine.mdx._rollingmill.machine import MDX40A
        if link is None:
            if port.upper().startswith(MDX_SIM_PORT):
                from brokcam.machine.mdx.sim import SimMdxLink
                link = SimMdxLink(time_scale=1.0)
            else:
                link = open_link(port)
        try:
            m = MDX40A(link)
            m.set_active_wcs(WCS_SLOT)
            s = None
            for _ in range(10):          # logo após ligar/reconectar a 1ª leitura pode falhar
                s = m.poll()
                if s is not None and s.ready:
                    break
                time.sleep(0.2)
        except Exception as exc:  # noqa: BLE001
            try:
                link.release()
            except Exception:  # noqa: BLE001
                pass
            raise MdxError(f"A MDX-40A não respondeu ao handshake USB: {exc}") from exc
        if s is None or not s.ready:
            link.release()
            raise MdxError("A MDX-40A não enviou o estado. Desligue e ligue a máquina e tente de novo.")
        self._link, self._m, self.port = link, m, port
        from brokcam.machine.mdx._rollingmill.probing import ZProbe
        self._probe = ZProbe(m)
        self.firmware = FirmwareInfo(kind="roland_mdx40a", version=m.firmware_id or "",
                                     machine="Roland MDX-40A", banner=m.firmware_id or "")
        self._reset_stream()
        self.state = ""
        self._last_error = False
        self._none_polls = 0
        self._running = True
        self._handle_state(s)
        self._thread = threading.Thread(target=self._loop, name="MdxController", daemon=True)
        self._thread.start()
        self._emit("on_connection", True)
        self._emit_line("info", f"Conectado: Roland MDX-40A ({m.firmware_id or 'firmware sem nome'}), "
                                f"modo {self.command_set_label}.")
        if not self.nc_ready:
            self._emit("on_message", "A MDX-40A está no modo RML-1: ela não aceita o G-code do BrokCAM. "
                                     "Ative o modo NC Code antes de enviar um programa.")

    def disconnect(self) -> None:
        self._shutdown(lost=False)

    def _shutdown(self, lost: bool) -> None:
        if not self._running and self._m is None:
            return
        was_streaming = self._streaming
        self._running = False
        t = self._thread
        if t is not None and t is not threading.current_thread():
            t.join(timeout=2.0)
        with self._io:
            if was_streaming and self._job is not None and not lost:
                try:
                    self._job.abort()
                    self._m.stop_motion()
                except Exception:  # noqa: BLE001
                    pass
            try:
                if self._probe is not None:
                    self._probe.close()
            except Exception:  # noqa: BLE001
                pass
            try:
                if self._link is not None:
                    self._link.release()
            except Exception:  # noqa: BLE001
                pass
            self._m = self._link = self._probe = None
        if was_streaming:
            self._finish_stream(False)
        self.state = ""
        self.status = None
        if lost:
            self._emit_line("info", "Conexão USB com a MDX-40A perdida.")
        self._emit("on_connection", False)

    # ================================================================== laço principal
    def _loop(self) -> None:
        next_poll = 0.0
        while self._running:
            now = time.monotonic()
            try:
                with self._io:
                    m = self._m
                    if m is None:
                        break
                    if self._job is not None and self._phase == "feeding":
                        self._job.service()
                    if now >= next_poll:
                        next_poll = now + self.poll_interval
                        if self._probe is not None and self._probe.active:
                            s = self._probe.poll()
                            self._probe.update(s)
                        else:
                            s = m.poll()
                        if s is None:
                            self._none_polls += 1
                        else:
                            self._none_polls = 0
                            self._handle_state(s)
                if self._none_polls >= 15:          # ~3 s sem resposta: cabo solto/desligada
                    self._shutdown(lost=True)
                    return
                self._advance_stream()
            except Exception:  # noqa: BLE001 - nunca deixa a thread morrer em silêncio
                log.exception("Erro no laço da MDX-40A")
                self._none_polls += 1
                if self._none_polls >= 15:
                    self._shutdown(lost=True)
                    return
            time.sleep(self.stream_tick if self._phase == "feeding" else 0.02)

    # ------------------------------------------------------------------ estado
    def _moving(self, s: Any) -> bool:
        from brokcam.machine.mdx._rollingmill.machine import FLAG_CMD_MOVE, FLAG_MOVING
        return bool(s is not None and s.flags & (FLAG_MOVING | FLAG_CMD_MOVE))

    def _handle_state(self, s: Any) -> None:
        from brokcam.machine.mdx._rollingmill.machine import (FLAG_DOOR, FLAG_ERROR, FLAG_SPINDLE,
                                                              FLAG_STATE, FLAG_STATE_SHIFT)
        self._raw_state = s
        m = self._m
        moving = self._moving(s)
        if moving:
            self._motion_seen_at = time.monotonic()
        code = (s.flags & FLAG_STATE) >> FLAG_STATE_SHIFT
        ping = m.last_ping_word if m is not None else None
        err = bool(s.flags & FLAG_ERROR) or code == 4 or bool(ping is not None and ping & 0x00100000)
        if s.flags & FLAG_DOOR:
            state = "Door"
        elif err:
            state = "Alarm"
        elif code in (0, 1):
            state = "Home"
        elif self._probe is not None and self._probe.active:
            state = "Run"
        elif self._streaming:
            if self._phase == "pause" or (self._user_paused and not moving):
                state = "Hold"
            else:
                state = "Run"
        elif moving:
            state = "Jog"
        else:
            state = "Idle"
        if err and not self._last_error and m is not None:
            try:
                code_err = m.read_error_status()
            except Exception:  # noqa: BLE001
                code_err = None
            self._emit("on_alarm", code_err if code_err is not None else -1, error_text(code_err))
        self._last_error = err
        off = tuple(m.wcs_offset[:3]) if m is not None else (0.0, 0.0, 0.0)
        mpos = (s.x_mm, s.y_mm, s.z_mm)
        wpos = tuple(a - b for a, b in zip(mpos, off))
        self.wco = (float(off[0]), float(off[1]), float(off[2]))
        spindle_on = bool(s.flags & FLAG_SPINDLE)
        feed_pct = m.cutting_feed_pct if m is not None else 100
        sp_pct = m.spindle_speed_pct if m is not None else 100
        st = {"state": state, "mpos": mpos, "wpos": wpos, "wco": self.wco,
              "feed": None, "spindle": float(s.spindle_rpm if spindle_on else 0),
              "ov": (feed_pct, 100, sp_pct), "pins": "", "a": s.a_deg}
        self.status = st
        if state != self.state:
            old, self.state = self.state, state
            self._emit("on_state_change", old, state)
        self._emit("on_status", st)

    # ================================================================== envio de programa
    def stream_program(self, lines: Iterable[str] | str, mode: str = "char", check: bool = False,
                       start_line: int = 1, *, m6_pause: bool = False, restore_state: bool = True,
                       safe_z: float = 5.0, **_: Any) -> list[str]:
        """Converte o programa para NC Code da MDX-40A e inicia o envio em segundo plano.

        Mesma assinatura do ``GrblController`` (``mode`` e ``m6_pause`` não se aplicam: o
        envio é sempre bloco a bloco e o M6 é removido; a pausa da troca é o M0).
        Progresso por ``on_progress(sent, acked, total)`` em linhas do programa original;
        fim por ``on_stream_done(ok)`` depois que a máquina parou de se mover.
        Devolve os avisos da conversão.
        """
        if check:
            raise MdxError("A MDX-40A não tem modo de verificação (como o $C do GRBL). Use a "
                           "simulação do BrokCAM para conferir o programa.")
        if not self.is_connected:
            raise MdxError("Não conectado.")
        if self._streaming:
            raise MdxError("Já existe um programa em envio.")
        if not self.nc_ready:
            raise MdxError("A MDX-40A está no modo RML-1 e travaria ao receber G-code. Ative o "
                           "modo NC Code (botão “Ativar modo NC” no painel da máquina) e envie de novo.")
        if self.state in ("Alarm", "Door", "Home"):
            raise MdxError({"Alarm": "A máquina está com erro. Resolva no painel da MDX-40A (ou desligue "
                                     "e ligue) antes de enviar.",
                            "Door": "A tampa da MDX-40A está aberta. Feche-a antes de enviar.",
                            "Home": "A MDX-40A ainda está inicializando. Aguarde e tente de novo."}
                           [self.state])
        if isinstance(lines, str):
            lines = lines.splitlines()
        lines = list(lines)
        start_line = max(1, int(start_line))
        warnings: list[str] = []
        if start_line > 1 and restore_state:
            from brokcam.machine import safety
            pp = safety.prepare_program(lines, start_line, m6_pause=False, safe_z_mm=safe_z)
            items, warnings = pp.items, list(pp.warnings)
        else:
            items = [(i, ln) for i, ln in enumerate(lines, start=1) if i >= start_line]
        prog = roland.convert([t for _, t in items])
        srcmap = [i for i, _ in items]
        for seg in prog.segments:
            for ln in seg.lines:
                ln.src = srcmap[ln.src - 1] if 0 < ln.src <= len(srcmap) else (start_line - 1 if ln.src == 0 else ln.src)
            seg.pause_line = srcmap[seg.pause_line - 1] if 0 < seg.pause_line <= len(srcmap) else seg.pause_line
        if not prog.ok:
            more = f"\n… e mais {len(prog.errors) - 8} problema(s)." if len(prog.errors) > 8 else ""
            raise MdxError("O programa não pode ser enviado à MDX-40A:\n" + "\n".join(prog.errors[:8]) + more)
        warnings += prog.warnings
        for w in warnings:
            self._emit_line("info", f"Aviso: {w}")
        with self._io:
            self._reset_stream()
            self._prog = prog
            self._stream_total = len(lines)
            self._stream_base = start_line - 1
            self._streaming = True
            self._stream_done.clear()
            self.last_stream_line = start_line - 1
            self._start_segment(0)
        n = len(prog.segments)
        self._emit_line("info", f"Enviando {prog.n_blocks} blocos NC à MDX-40A"
                                + (f" em {n} partes (pausas de troca de ferramenta)." if n > 1 else "."))
        return warnings

    def _start_segment(self, idx: int) -> None:
        from brokcam.machine.mdx._rollingmill.cutjob import CutJob, NCLintError
        assert self._prog is not None
        seg = self._prog.segments[idx]
        data = seg.text().encode("ascii", errors="replace")
        try:
            job = CutJob.from_bytes(self._m, data, filename=f"BrokCAM parte {idx + 1}")
        except NCLintError as exc:
            msgs = "; ".join(f"bloco {w.line}: {w.message}" for w in exc.warnings[:5])
            self._finish_stream(False)
            raise MdxError(f"O programa convertido foi recusado pelo verificador NC: {msgs}") from exc
        self._seg_idx = idx
        self._job = job
        self._user_paused = False
        self._phase = "feeding"
        self._phase_since = time.monotonic()
        job.run()

    def _src_of_block(self, idx: int) -> int:
        if self._prog is None:
            return 0
        lines = self._prog.segments[self._seg_idx].lines
        if idx <= 0:
            return self._stream_base
        return lines[min(idx, len(lines)) - 1].src

    def _advance_stream(self) -> None:
        if not self._streaming or self._job is None:
            return
        job = self._job
        now = time.monotonic()
        if self._phase == "feeding":
            acked = self._src_of_block(job.block_idx)
            if acked > self.last_stream_line:
                self.last_stream_line = acked
            if now - self._last_progress_t > 0.05:
                self._last_progress_t = now
                sent = self._src_of_block(job.block_idx + (1 if job.in_flight else 0))
                self._emit("on_progress", sent, self.last_stream_line, self._stream_total)
            if job.state == job.DONE:
                self._phase, self._phase_since = "draining", now
            elif job.state == job.ERROR:
                err = job.error or "erro"
                if err != "aborted":
                    with self._io:
                        code = self._m.read_error_status() if self._m is not None else None
                    where = self._src_of_block(job.block_idx + 1)
                    msg = f"A MDX-40A recusou o bloco: {error_text(code) if code else err}"
                    self._emit("on_error", code if code is not None else -1, msg, where)
                    self._emit_line("info", f"Detalhe técnico: {err}")
                self._finish_stream(False)
        elif self._phase == "draining":
            # espera os blocos no buffer da máquina terminarem de executar
            if now - self._phase_since < 0.6 or self._moving(self._raw_state) \
                    or now - self._motion_seen_at < 0.6:
                return
            assert self._prog is not None
            if self._seg_idx + 1 < len(self._prog.segments):
                nxt = self._prog.segments[self._seg_idx + 1]
                self._phase, self._phase_since = "pause", now
                self._emit("on_progress", nxt.pause_line, nxt.pause_line, self._stream_total)
                self.last_stream_line = nxt.pause_line
                self._emit("on_message", f"Pausa (M0): {nxt.pause_before.rstrip('.')}. Clique em Retomar para continuar.")
                self._emit_line("info", f"Pausa na linha {nxt.pause_line}: {nxt.pause_before}")
                if self._raw_state is not None:
                    self._handle_state(self._raw_state)
            else:
                self._emit("on_progress", self._stream_total, self._stream_total, self._stream_total)
                self.last_stream_line = self._stream_total
                self._finish_stream(True)

    def _finish_stream(self, ok: bool) -> None:
        if not self._streaming:
            return
        self._streaming = False
        self._phase = ""
        self._job = None
        self._user_paused = False
        self._stream_done.set()
        if self._raw_state is not None and self._m is not None:
            self._handle_state(self._raw_state)
        self._emit("on_stream_done", bool(ok))

    def wait_stream(self, timeout: float | None = None) -> bool:
        return self._stream_done.wait(timeout)

    def wait_idle(self, timeout: float = 30.0) -> bool:
        t0 = time.monotonic()
        time.sleep(min(0.4, self.poll_interval * 2))
        while time.monotonic() - t0 < timeout:
            if self.state == "Idle" and time.monotonic() - self._motion_seen_at > 0.3:
                return True
            time.sleep(0.05)
        return False

    # ------------------------------------------------------------------ pausa / parada
    def pause(self) -> None:
        """Pausa o envio.

        Padrão (``instant_pause = False``): para de mandar blocos; a máquina termina o bloco
        que já recebeu (o envio é um bloco por vez) e para. É a pausa "até o fim da linha".

        Com ``instant_pause = True`` (experimental) manda também o comando de pausa do NC
        (:data:`PAUSE_WVALUE`), que deve parar no meio do bloco como o VPanel. Como o código
        não está confirmado, a origem G54 é lida antes e depois: se ela mudar, a máquina é
        parada na hora, a opção é desligada e o usuário é avisado (refaça o zero).
        """
        warn: str | None = None
        with self._io:
            if not (self._streaming and self._phase == "feeding" and self._job is not None) \
                    or self._user_paused:
                return
            self._job.pause()
            self._user_paused = True
            if not (self.instant_pause and self._m is not None):
                self._emit_line("info", "Pausa pedida: a MDX-40A termina o bloco que já recebeu e para.")
                return
            m = self._m
            before = self._read_origin()
            try:
                m._link.vend_set(PAUSE_WVALUE)
            except Exception as exc:  # noqa: BLE001
                self._emit_line("info", f"Pausa instantânea falhou ({exc}); a máquina termina o bloco atual.")
                return
            self._instant_paused = True
            self._origin_at_pause = before
            after = self._read_origin()
            if before is not None and after is not None and \
                    max(abs(a - b) for a, b in zip(before, after)) > 0.0005:
                warn = (f"A origem G54 mudou ao mandar a pausa instantânea (antes X{before[0]:.3f} "
                        f"Y{before[1]:.3f} Z{before[2]:.3f}, agora X{after[0]:.3f} Y{after[1]:.3f} "
                        f"Z{after[2]:.3f}). A máquina foi parada e a pausa instantânea desligada. "
                        "Refaça o zero de trabalho antes de continuar.")
            else:
                self._emit_line("info", "Pausa instantânea (experimental) enviada à MDX-40A.")
        if warn is not None:
            self.instant_pause = False
            self.stop()
            self._emit("on_error", -1, warn, self.last_stream_line)

    def _read_origin(self) -> tuple[float, float, float] | None:
        """Origem G54 lida da máquina agora (mm) ou ``None`` se não deu para ler."""
        if self._m is None:
            return None
        try:
            o = self._m.get_wcs_origin(WCS_SLOT)
        except Exception:  # noqa: BLE001
            return None
        return (float(o[0]), float(o[1]), float(o[2])) if o else None

    feed_hold = pause

    def resume(self) -> None:
        with self._io:
            if not self._streaming:
                return
            if self._phase == "pause" and self._prog is not None:
                self._emit_line("info", "Retomando: enviando a próxima parte do programa.")
                try:
                    self._start_segment(self._seg_idx + 1)
                except MdxError as exc:
                    self._emit("on_error", -1, str(exc), self.last_stream_line)
            elif self._user_paused and self._job is not None:
                if self._instant_paused and self._m is not None:
                    try:
                        self._m._link.vend_set(RESUME_WVALUE)
                    except Exception as exc:  # noqa: BLE001
                        self._emit("on_error", -1, f"Não foi possível retomar a MDX-40A: {exc}",
                                   self.last_stream_line)
                        return
                    self._instant_paused = False
                self._user_paused = False
                self._job.run()

    cycle_start = resume

    def stop(self) -> None:
        """Parada imediata: encerra o envio, para o movimento e desliga o spindle."""
        with self._io:
            if self._job is not None:
                try:
                    self._job.abort()
                except Exception:  # noqa: BLE001
                    pass
            if self._probe is not None and self._probe.active:
                self._probe.cancel("Sensor Z0 interrompido pelo usuário")
            if self._m is not None:
                self._m.stop_motion()
                self._m.spindle_off()
            self._instant_paused = False
        self._finish_stream(False)

    soft_reset = stop

    def safe_stop(self, timeout: float = 15.0) -> bool:
        """Na MDX a parada já preserva a posição (não há reset que a perca)."""
        self.stop()
        return True

    def jog_cancel(self) -> None:
        with self._io:
            if self._m is not None and not self._streaming:
                self._m.stop_motion()

    def send_realtime(self, cmd: bytes) -> bool:
        """Traduz os bytes de tempo real do GRBL usados pela interface."""
        b = bytes(cmd)[:1]
        if not b:
            return False
        c = b[0]
        act = {ord("!"): self.pause, ord("~"): self.resume, 0x18: self.stop, 0x85: self.jog_cancel,
               0x90: lambda: self.feed_override("reset"), 0x91: lambda: self.feed_override("+10"),
               0x92: lambda: self.feed_override("-10"), 0x93: lambda: self.feed_override("+1"),
               0x94: lambda: self.feed_override("-1"), 0x99: lambda: self.spindle_override("reset"),
               0x9A: lambda: self.spindle_override("+10"), 0x9B: lambda: self.spindle_override("-10"),
               0x9C: lambda: self.spindle_override("+1"), 0x9D: lambda: self.spindle_override("-1"),
               0x9E: self.toggle_spindle_stop}.get(c)
        if act is None:
            return False
        act()
        return True

    # ------------------------------------------------------------------ overrides
    @staticmethod
    def _apply(pct: int, action: str) -> int:
        a = str(action).strip().lower()
        if a in ("reset", "100"):
            return 100
        try:
            return max(10, min(200, pct + int(a)))
        except ValueError:
            return pct

    def feed_override(self, action: str) -> None:
        with self._io:
            if self._m is not None:
                self._m.set_cutting_feed(self._apply(self._m.cutting_feed_pct, action))

    def spindle_override(self, action: str) -> None:
        with self._io:
            if self._m is not None:
                self._m.set_spindle_override(self._apply(self._m.spindle_speed_pct, action))

    def rapid_override(self, percent: int) -> None:
        self._emit_line("info", "A MDX-40A não tem override de rápidos pelo USB.")

    def toggle_spindle_stop(self) -> None:
        from brokcam.machine.mdx._rollingmill.machine import FLAG_SPINDLE
        with self._io:
            if self._m is None or self._streaming:
                return
            if self._m.state.flags & FLAG_SPINDLE:
                self._m.spindle_off()
            else:
                self._m.spindle_on_rpm(self._m.spindle_target_rpm)

    # ================================================================== movimentos manuais
    def _require_idle(self) -> None:
        if not self.is_connected:
            raise MdxError("Não conectado.")
        if self._streaming:
            raise MdxError("Há um programa em envio.")
        if self._probe is not None and self._probe.active:
            raise MdxError("O sensor Z0 está em andamento.")

    def jog(self, dx: float = 0.0, dy: float = 0.0, dz: float = 0.0, feed: float = 1000.0,
            incremental: bool = True, wait: bool = False) -> None:
        """Movimento manual relativo (mm). Com ``incremental=False``, alvo em coordenadas de trabalho."""
        self._require_idle()
        if not incremental:
            self.goto(dx, dy, dz, safe_z=None, feed=feed)
            return
        speed = int(max(self.JOG_FEED_MIN, min(self.JOG_FEED_MAX, float(feed))))
        d = [round(float(v) * 1000) for v in (dx, dy, dz)]
        if not any(d):
            return
        with self._io:
            self._m._send_jog(speed, d[0], d[1], d[2], 0)
        self._motion_seen_at = time.monotonic()
        if wait:
            self.wait_idle(60.0)

    def _work_to_machine(self, x: float | None, y: float | None, z: float | None) -> list[float]:
        s = self._raw_state
        cur = [s.x_mm, s.y_mm, s.z_mm, s.a_deg] if s is not None else [0.0] * 4
        off = list(self._m.wcs_offset)
        out = list(cur)
        for i, v in enumerate((x, y, z)):
            if v is not None:
                out[i] = off[i] + float(v)
        out[2] = min(out[2], 0.0)            # Z de máquina 0 = topo; acima disso o firmware trava
        return out

    def _move_abs(self, target: list[float], feed: float | None) -> None:
        speed = int(max(self.JOG_FEED_MIN, min(self.JOG_FEED_MAX, float(feed or self.JOG_FEED_MAX))))
        with self._io:
            self._m.move_to_machine_pos(target[0], target[1], target[2], target[3], speed=speed)
        self._motion_seen_at = time.monotonic()
        if not self.wait_idle(120.0):
            raise MdxError("A MDX-40A não terminou o movimento a tempo.")

    def goto(self, x: float | None = None, y: float | None = None, z: float | None = None,
             safe_z: float | None = 5.0, feed: float | None = None) -> None:
        """Vai para coordenadas de TRABALHO (G54). Com ``safe_z``, sobe antes de mover XY."""
        self._require_idle()
        if safe_z is not None and (x is not None or y is not None):
            up = self._work_to_machine(None, None, safe_z)
            s = self._raw_state
            if s is None or up[2] > s.z_mm:          # só sobe, nunca desce para "subir"
                self._move_abs(up, None)
        if x is not None or y is not None:
            self._move_abs(self._work_to_machine(x, y, None), feed)
        if z is not None:
            self._move_abs(self._work_to_machine(None, None, z), feed)

    def goto_work_zero(self, z_safe: float = 5.0, z_final: float | None = None) -> None:
        self.goto(0.0, 0.0, z_final, safe_z=z_safe)

    def move_to_view_position(self) -> None:
        """Leva a mesa para a frente (posição de visualização), para colocar/tirar a peça."""
        self._require_idle()
        with self._io:
            self._m.move_to_view_position()
        self._motion_seen_at = time.monotonic()

    # ------------------------------------------------------------------ zero de trabalho
    def work_offset(self, fresh: bool = False) -> tuple[float, float, float]:
        if fresh and self._m is not None:
            with self._io:
                o = self._m.get_wcs_origin(WCS_SLOT)
                if o:
                    self._m._wcs_offset = o
        off = self._m.wcs_offset if self._m is not None else (0.0, 0.0, 0.0)
        return (float(off[0]), float(off[1]), float(off[2]))

    def set_position(self, x: float | None = None, y: float | None = None, z: float | None = None,
                     wcs: int = 1) -> bool:
        """Declara que a posição atual vale ``x``/``y``/``z`` no zero de trabalho (grava G54 na máquina)."""
        self._require_idle()
        if int(wcs) != 1:
            raise MdxError("Na MDX-40A o BrokCAM usa só o sistema G54.")
        if x is None and y is None and z is None:
            raise ValueError("Informe ao menos um eixo.")
        with self._io:
            pos = self._m.read_position()
            if pos is None:
                raise MdxError("Não foi possível ler a posição atual da MDX-40A.")
            o = self._m.get_wcs_origin(WCS_SLOT) or self._m.wcs_offset
            new = list(o)
            for i, v in enumerate((x, y, z)):
                if v is not None:
                    new[i] = pos[i] - float(v)
            ok = self._m.write_wcs_origin(WCS_SLOT, *new)
        if not ok:
            raise MdxError("A MDX-40A não confirmou a gravação do zero de trabalho.")
        self._emit_line("info", "Zero de trabalho (G54) gravado na MDX-40A.")
        return True

    def set_work_zero(self, axes: str = "XYZ") -> bool:
        ax = [a for a in "XYZ" if a in axes.upper()]
        if not ax:
            raise ValueError("Informe ao menos um eixo.")
        return self.set_position(**{a.lower(): 0.0 for a in ax})

    def adjust_work_z(self, delta: float, wcs: int = 1) -> bool:
        """``delta`` > 0 faz o programa cortar MAIS FUNDO (abaixa o zero Z)."""
        self._require_idle()
        with self._io:
            o = list(self._m.get_wcs_origin(WCS_SLOT) or self._m.wcs_offset)
            o[2] -= float(delta)
            ok = self._m.write_wcs_origin(WCS_SLOT, *o)
        if not ok:
            raise MdxError("A MDX-40A não confirmou a gravação do zero Z.")
        return True

    def select_wcs(self, n: int) -> None:
        if int(n) != 1:
            raise MdxError("Na MDX-40A o BrokCAM usa só o sistema G54.")

    # ------------------------------------------------------------------ spindle / sensor
    def spindle(self, on: bool, rpm: float = 10000.0, ccw: bool = False) -> None:
        self._require_idle()
        if ccw:
            raise MdxError("O spindle da MDX-40A só gira no sentido horário (M3).")
        with self._io:
            if on:
                self._m.spindle_on_rpm(int(max(self.RPM_MIN, min(self.RPM_MAX, rpm))))
            else:
                self._m.spindle_off()

    def probe_z(self, timeout: float = 150.0, **_ignored: Any) -> float:
        """Ciclo do sensor Z0 da Roland: a ferramenta desce até tocar o sensor (colocado
        sobre a peça) e a máquina grava o Z0 do G54 descontando a espessura do sensor.

        Devolve o Z de máquina da nova origem. Levanta ``MdxError`` se o sensor não estiver
        conectado, a tampa estiver aberta, o spindle ligado ou o resultado não puder ser
        conferido. Parâmetros da sonda GRBL (``depth``, ``feed``, ``plate_thickness``…) são
        ignorados: a MDX usa os valores configurados nela.
        """
        self._require_idle()
        z_before = float(self.work_offset(fresh=True)[2])
        with self._io:
            try:
                self._probe.start()
            except ValueError as exc:
                raise MdxError(_probe_error_pt(str(exc))) from exc
        self._emit_line("info", "Sensor Z0: descendo até tocar o sensor…")
        t0 = time.monotonic()
        while self._probe is not None and self._probe.active:
            if time.monotonic() - t0 > timeout:
                self.stop()
                raise MdxError("O sensor Z0 não terminou a tempo; o movimento foi parado.")
            time.sleep(0.05)
        msg = self._probe.message if self._probe is not None else ""
        if "ended" not in msg:
            raise MdxError("O ciclo do sensor Z0 não foi concluído; o Z0 não foi confirmado. "
                           f"({msg})")
        z_after = float(self.work_offset(fresh=True)[2])
        if abs(z_after - z_before) < 0.0005:
            # o ciclo rodou, mas a origem G54 lida de volta não mudou: o firmware pode ter gravado
            # o Z0 em outro sistema de coordenadas. Não confiar nesse zero para cortar.
            raise MdxError("O sensor Z0 tocou, mas o Z0 do G54 lido de volta não mudou "
                           f"(continua {z_after:.3f} mm de máquina). Não envie programas com esse zero: "
                           "confira a profundidade com um jog cuidadoso ou zere o Z com o botão Z0.")
        self._emit_line("info", f"Sensor Z0: Z0 do G54 passou de {z_before:.3f} para {z_after:.3f} mm "
                                "(coordenadas de máquina).")
        return z_after

    # ------------------------------------------------------------------ modo NC
    def set_nc_mode(self) -> bool:
        """Grava na MDX-40A o conjunto de comandos "NC Code" (persistente na máquina).

        Só chame depois de o usuário confirmar. O VPanel volta a funcionar normalmente com
        programas NC; para RML-1 é preciso mudar de novo (no VPanel ou aqui).
        """
        self._require_idle()
        from brokcam.machine.mdx._rollingmill.machine import CMDSET_NC
        with self._io:
            ok = bool(self._m.set_command_set(CMDSET_NC))
        if ok:
            self._emit_line("info", "Modo NC Code gravado na MDX-40A.")
        return ok

    # ================================================================== o que não existe na MDX
    def home(self, *_: Any, **__: Any) -> None:
        raise MdxError("A MDX-40A faz o referenciamento (homing) sozinha ao ser ligada; não há "
                       "comando de homing pelo USB.")

    def unlock(self) -> None:
        code = None
        if self._m is not None:
            with self._io:
                code = self._m.read_error_status()
        raise MdxError("Os erros da MDX-40A são liberados na própria máquina (botões do painel) "
                       "ou desligando e ligando. " + (f"Erro atual: {error_text(code)}" if code else ""))

    def send_command(self, cmd: str, wait: bool = True, timeout: float = 10.0) -> None:
        raise MdxError("A MDX-40A não aceita comandos avulsos pelo console. Use o jog, os botões "
                       "de zero e spindle, ou envie um programa.")

    def read_settings(self, timeout: float = 5.0) -> dict[int, float]:
        raise MdxError("A MDX-40A não tem configurações $$ (são do GRBL).")

    def detect_firmware(self, timeout: float = 5.0) -> FirmwareInfo:
        return self.firmware

    # ================================================================== callbacks
    def _emit(self, name: str, *args: Any) -> None:
        cb = getattr(self, name, None)
        if cb is None:
            return
        try:
            cb(*args)
        except Exception:  # noqa: BLE001
            log.exception("Callback %s falhou", name)

    def _emit_line(self, direction: str, text: str) -> None:
        self._emit("on_line", direction, text)


_PROBE_ERRORS = {
    "not connected": "O sensor Z0 não está conectado à MDX-40A.",
    "already in contact": "O sensor Z0 já está encostado na ferramenta. Suba o Z antes.",
    "close the cover": "Feche a tampa e resolva os erros da máquina antes de usar o sensor Z0.",
    "spindle off": "Desligue o spindle antes de usar o sensor Z0.",
    "fresh idle": "A máquina precisa estar parada para usar o sensor Z0.",
    "already active": "O ciclo do sensor Z0 já está em andamento.",
}


def _probe_error_pt(text: str) -> str:
    low = text.lower()
    for k, v in _PROBE_ERRORS.items():
        if k in low:
            return v
    return f"Não foi possível iniciar o sensor Z0: {text}"
