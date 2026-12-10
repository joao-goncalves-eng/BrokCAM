"""Roland MDX-40A virtual: implementa o mesmo "link" USB do RollingMill (``vend_set``,
``vend_get``, ``bulk_write``) emulando o firmware o suficiente para testar o BrokCAM sem a
máquina (porta ``SIMULADOR-MDX``).

Emula: handshake, bloco de estado (0x0100) com posição e flags, palavra de ping (0x0001),
leituras "Pattern B" (SET → ping[3] = tamanho → GET 0x0003), configuração (modo RML-1/NC),
origens G54…, jog relativo, movimento absoluto, parada, spindle, overrides, sensor Z0 e o
consumo de blocos NC (contador 0x0200), movendo a posição conforme G00/G01 (G90/G91, G54).

Não é um modelo fiel do firmware: serve para testes e demonstração. ``time_scale`` controla
a duração dos movimentos (0 = instantâneo; 1 = tempo real pelo avanço).
"""
from __future__ import annotations

import re
import struct
import threading
import time
from typing import Any

__all__ = ["SimMdxLink"]

_STATE_IDLE = 2
_FLAG_NC_READY = 0x00800000
_FLAG_MOVING = 0x00400000
_FLAG_CMD_MOVE = 0x04000000
_FLAG_SPINDLE = 0x08000000
_FLAG_DOOR = 0x10000000
_FLAG_ERROR = 0x00001000
_PING_ERROR = 0x00100000

# slot do RollingMill (1 = User, 2 = EXOFS, 3..8 = G54..G59) por wValue
_WCS_READ = {0x030b: 1, 0x3202: 2, 0x3203: 3, 0x3204: 4, 0x3205: 5, 0x3206: 6, 0x3207: 7,
             0x3208: 8, 0x3209: 9, 0x320a: 10}
_WCS_WRITE = {0x030c: 1, 0x3335: 2, 0x3336: 3, 0x3337: 4, 0x3338: 5, 0x3339: 6, 0x333a: 7,
              0x333b: 8, 0x333c: 9, 0x333d: 10}
_WORD = re.compile(r"([A-Z])([-+]?\d*\.?\d+)")


class SimMdxLink:
    """Link USB falso com um "firmware" mínimo da MDX-40A."""

    def __init__(self, command_set: int = 1, time_scale: float = 0.0,
                 start_pos: tuple[float, float, float] = (0.0, 0.0, 0.0),
                 sensor_connected: bool = True, fail_on: str | None = None) -> None:
        self.lock = threading.RLock()
        self.config = bytearray([0, command_set, 1, 0, 1, 0])
        self.time_scale = float(time_scale)
        self.pos = [float(start_pos[0]), float(start_pos[1]), float(start_pos[2]), 0.0]
        # G54 = slot 3: zero de trabalho de exemplo (placa sobre a mesa)
        self.origins: dict[int, list[float]] = {i: [0.0, 0.0, 0.0, 0.0] for i in range(1, 11)}
        self.origins[3] = [50.0, 50.0, -60.0, 0.0]
        self.sensor_connected = sensor_connected
        self.sensor_thickness_mm = 15.0
        self.fail_on = fail_on
        self.door_open = False
        self.error_code = 0
        self.spindle_rpm = 0
        self.spindle_pct = 100
        self.feed_pct = 100
        self.nc_paused = False            # pausa do NC (0x03f0/0x03f1, experimental)
        self._paused_left = 0.0
        self.nc_counter = 0
        self.nc_log: list[str] = []
        self.bracket_open = False
        self.released = False
        self._moving_until = 0.0
        self._response = b""
        self._abs = True
        self._wcs = 3
        self.sets: list[tuple[int, bytes]] = []      # histórico (testes)

    # ------------------------------------------------------------------ link
    def release(self) -> None:
        self.released = True

    def __enter__(self) -> "SimMdxLink":
        return self

    def __exit__(self, *_: Any) -> None:
        self.release()

    def vend_set(self, wValue: int, data: bytes = b"") -> None:
        with self.lock:
            data = bytes(data)
            self.sets.append((wValue, data))
            if wValue in _WCS_WRITE:
                self.origins[_WCS_WRITE[wValue]] = [v / 1000.0 for v in struct.unpack(">4i", data)]
            elif wValue == 0x04f5:                        # jog relativo
                speed, _f, dx, dy, dz, da = struct.unpack(">HH4i", data)
                self._move_to([self.pos[0] + dx / 1000, self.pos[1] + dy / 1000,
                               self.pos[2] + dz / 1000, self.pos[3] + da / 1000], speed)
            elif wValue == 0x04f7:                        # movimento absoluto (máquina)
                speed, _f, x, y, z, a = struct.unpack(">HH4i", data)
                self._move_to([x / 1000, y / 1000, z / 1000, a / 1000], speed)
            elif wValue == 0x03f3:                        # parar movimento
                self._moving_until = 0.0
                self.nc_paused = False
                self._paused_left = 0.0
            elif wValue == 0x03f0:                        # pausa do NC no meio do bloco
                if not self.nc_paused:
                    self.nc_paused = True
                    self._paused_left = max(0.0, self._moving_until - time.monotonic())
                    self._moving_until = 0.0
            elif wValue == 0x03f1:                        # retomada do NC
                if self.nc_paused:
                    self.nc_paused = False
                    self._moving_until = time.monotonic() + self._paused_left
                    self._paused_left = 0.0
            elif wValue == 0x3006:
                self.spindle_rpm = struct.unpack(">I", data)[0]
            elif wValue == 0x3008:
                self.spindle_pct = data[0]
            elif wValue == 0x0307:
                self.feed_pct = data[0]
            elif wValue == 0x3107:
                self.config = bytearray(data[:6])
            elif wValue == 0x1109:
                self.bracket_open = data[:1] == b"\x00"
            elif wValue == 0x3902:                        # sensor Z0: desce até tocar
                slot = struct.unpack(">HHH", data)[0]
                plate_top = -55.0
                self._move_to([self.pos[0], self.pos[1], plate_top + self.sensor_thickness_mm,
                               self.pos[3]], 300)
                o = self.origins.setdefault(slot, [0.0, 0.0, 0.0, 0.0])
                o[2] = plate_top
                self._moving_until = max(self._moving_until, time.monotonic() + 0.3)
            elif not data and wValue not in (0x03f0, 0x03f1, 0x03f2, 0x3009, 0x2425, 0x0500):
                self._response = self._pattern_b(wValue)     # leitura "Pattern B"

    def vend_get(self, wValue: int, length: int) -> bytes:
        with self.lock:
            if wValue == 0x0001:
                resp_len = min(len(self._response), 255)
                word = (_PING_ERROR if self.error_code else 0) | (resp_len << 24)
                return struct.pack("<I", word)
            if wValue == 0x0002:
                return struct.pack(">BBH", 0, 0, 0x1234)
            if wValue == 0x0003:
                out, self._response = self._response[:length], b""
                return out
            if wValue == 0x0100:
                return self._state_block()[:length]
            if wValue == 0x0200:
                return struct.pack(">I", self.nc_counter & 0xFFFFFFFF)
            return b"\x00" * length

    def bulk_write(self, data: bytes) -> int:
        with self.lock:
            text = bytes(data).decode("ascii", errors="replace").strip()
            if self.config[1] == 0 and text:                # modo RML-1: G-code trava
                self.error_code = 0x0001
                return len(data)
            if self.fail_on and self.fail_on in text:
                self.error_code = 0x0707
                return len(data)
            self.nc_log.append(text)
            self._exec_nc(text)
            self.nc_counter = (self.nc_counter + len(data)) & 0xFFFFFFFF
            return len(data)

    # ------------------------------------------------------------------ "firmware"
    @property
    def moving(self) -> bool:
        return time.monotonic() < self._moving_until

    def _move_to(self, target: list[float], speed_mm_min: float) -> None:
        dist = max(abs(a - b) for a, b in zip(target[:3], self.pos[:3]))
        self.pos = list(target)
        dur = dist / max(float(speed_mm_min), 1.0) * 60.0 * self.time_scale
        self._moving_until = time.monotonic() + max(dur, 0.25 if self.time_scale > 0 else 0.0)

    def _exec_nc(self, text: str) -> None:
        if not text or text.startswith("%"):
            return
        words = {m.group(1): float(m.group(2)) for m in _WORD.finditer(text.upper())}
        gs = [int(float(g)) for g in re.findall(r"G(\d+)", text.upper())]
        if 90 in gs:
            self._abs = True
        if 91 in gs:
            self._abs = False
        for g in gs:
            if 54 <= g <= 59:
                self._wcs = g - 51
        ms = [int(m) for m in re.findall(r"M(\d+)", text.upper())]
        if 3 in ms:
            self.spindle_rpm = int(words.get("S", self.spindle_rpm or 4500))
        if 5 in ms or 2 in ms or 30 in ms:
            self.spindle_rpm = 0
        if any(k in words for k in "XYZ") and 4 not in gs:
            o = self.origins.get(self._wcs, [0.0] * 4)
            tgt = list(self.pos)
            for i, k in enumerate("XYZ"):
                if k in words:
                    tgt[i] = (o[i] + words[k]) if self._abs else (self.pos[i] + words[k])
            self._move_to(tgt, words.get("F", 3000.0))

    def _flags(self) -> int:
        f = _FLAG_NC_READY | (_STATE_IDLE << 16)
        if self.moving:
            f |= _FLAG_MOVING | _FLAG_CMD_MOVE
        if self.spindle_rpm:
            f |= _FLAG_SPINDLE
        if self.door_open:
            f |= _FLAG_DOOR
        if self.error_code:
            f |= _FLAG_ERROR
        return f

    def _state_block(self) -> bytes:
        x, y, z, a = (round(v * 1000) for v in self.pos)
        return struct.pack(">I4iI", self._flags(), x, y, z, a, self.spindle_rpm or 4500) + b"\x00" * 8

    def _pattern_b(self, wValue: int) -> bytes:
        if wValue == 0x0101:
            return b"MDX-40A Ver.SIM\x00"
        if wValue == 0x3106:
            return bytes(self.config)
        if wValue == 0x3900:
            return struct.pack(">I", round(self.sensor_thickness_mm * 1000))
        if wValue == 0x3005:
            return struct.pack(">2I", 4500, 15000)
        if wValue == 0x3003:
            return struct.pack(">I", self.spindle_rpm)
        if wValue == 0x3800:
            return b"\x00"
        if wValue == 0x2100:
            return struct.pack(">5H", 0, self.error_code, 0, 0, 0)
        if wValue == 0x2001:
            return bytes([0, 0x04 if self.sensor_connected else 0])
        if wValue == 0x0301:
            return struct.pack(">4i", *(round(v * 1000) for v in self.pos))
        if wValue in _WCS_READ:
            return struct.pack(">4i", *(round(v * 1000) for v in self.origins[_WCS_READ[wValue]]))
        if wValue == 0x05f0:
            return struct.pack(">8I", *([1_000_000] * 4 + [1_000_000] * 4))
        if wValue == 0x3804:
            return b"\x00" * 24
        if wValue == 0x3801:
            return b"\x00" * 12
        if wValue == 0x2405:
            return b"\x00" * 16
        return b"\x00" * 16
