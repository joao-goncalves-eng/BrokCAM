"""Suporte à fresadora Roland MDX-40A (USB), com a mesma interface do controlador GRBL.

* ``controller.MdxController`` — controlador usado pela interface;
* ``link`` — abertura do USB (pyusb/libusb, driver WinUSB no Windows) e mensagens de erro;
* ``sim.SimMdxLink`` — máquina virtual (porta ``SIMULADOR-MDX``);
* ``_rollingmill/`` — protocolo USB do projeto RollingMill (MIT), ver ``VENDORED.md``.

A conversão do G-code GRBL para o NC Code da Roland fica em ``brokcam.gcode.roland``.
"""
from brokcam.machine.mdx.controller import MdxController, MdxError
from brokcam.machine.mdx.link import MDX_PORT, MDX_SIM_PORT, MdxConnectionError, is_mdx_port

__all__ = ["MdxController", "MdxError", "MdxConnectionError", "MDX_PORT", "MDX_SIM_PORT",
           "is_mdx_port"]
