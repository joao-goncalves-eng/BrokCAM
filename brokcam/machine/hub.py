"""Escolha automática do controlador pela porta (estilo "selecionar a impressora").

A interface usa UM objeto controlador. ``MachineHub`` guarda o controlador GRBL
(MKS DLC32, Arduino, Grbl_Esp32 — porta COM, ``tcp://`` ou simuladores) e o da Roland
MDX-40A (``USB:MDX-40A`` ou ``SIMULADOR-MDX``); ``connect(porta)`` ativa o certo e todos os
outros atributos/métodos são repassados ao controlador ativo. Os callbacks (``on_status``
etc.) são ligados aos dois, então a interface não precisa saber qual máquina está usando —
quando precisar (para esconder controles que não existem na MDX), consulta :attr:`kind`.
"""
from __future__ import annotations

from typing import Any

from brokcam.machine.grbl import GrblController
from brokcam.machine.mdx.link import is_mdx_port

__all__ = ["MachineHub", "MACHINE_KINDS"]

#: tipo → nome exibido
MACHINE_KINDS = {"grbl": "GRBL (MKS DLC32, Arduino, Grbl_Esp32…)", "mdx": "Roland MDX-40A"}

_SHARED = ("on_status", "on_line", "on_progress", "on_alarm", "on_error", "on_state_change",
           "on_connection", "on_stream_done", "on_message", "echo_stream")


class MachineHub:
    """Fachada que repassa tudo ao controlador da máquina conectada."""

    def __init__(self, grbl: Any = None, mdx: Any = None) -> None:
        if mdx is None:
            from brokcam.machine.mdx.controller import MdxController
            mdx = MdxController()
        object.__setattr__(self, "_grbl", grbl if grbl is not None else GrblController())
        object.__setattr__(self, "_mdx", mdx)
        object.__setattr__(self, "_active", self._grbl)

    # ------------------------------------------------------------------ repasse
    def __getattr__(self, name: str) -> Any:
        # só é chamado para nomes que o próprio hub não tem
        return getattr(object.__getattribute__(self, "_active"), name)

    def __setattr__(self, name: str, value: Any) -> None:
        if name in _SHARED:
            setattr(self._grbl, name, value)
            setattr(self._mdx, name, value)
        elif hasattr(type(self), name):
            object.__setattr__(self, name, value)
        else:
            setattr(self._active, name, value)

    # ------------------------------------------------------------------ escolha
    @property
    def active(self) -> Any:
        return self._active

    @property
    def kind(self) -> str:
        """``"grbl"`` ou ``"mdx"`` — a máquina selecionada (a última conectada)."""
        return getattr(self._active, "kind", "grbl")

    def controller_for(self, port: str) -> Any:
        return self._mdx if is_mdx_port(port) else self._grbl

    def list_ports(self) -> list[tuple[str, str]]:
        ports = list(GrblController.list_ports())
        try:
            ports += list(self._mdx.list_ports())
        except Exception:  # noqa: BLE001 - pyusb ausente não pode esconder as portas COM
            pass
        return ports

    def connect(self, port: str, *args: Any, **kwargs: Any) -> Any:
        target = self.controller_for(port)
        cur = self._active
        if cur is not target and getattr(cur, "is_connected", False):
            raise RuntimeError("Desconecte a máquina atual antes de conectar outra.")
        object.__setattr__(self, "_active", target)
        return target.connect(port, *args, **kwargs)

    def disconnect(self) -> None:
        self._active.disconnect()
