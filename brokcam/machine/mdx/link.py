"""Conexão USB com a Roland MDX-40A (pyusb + libusb) e mensagens de erro em PT-BR.

A MDX-40A não é uma porta COM: no Windows o driver da Roland a apresenta como uma
**impressora** (USBPRINT), que só o VPanel sabe usar. Para o BrokCAM falar com ela
diretamente é preciso trocar esse driver pelo **WinUSB** (com o programa Zadig — passo a
passo em ``docs/INSTALACAO.md``). A troca é reversível: reinstalar o driver da Roland
devolve a máquina ao VPanel.

O pyusb precisa da biblioteca libusb-1.0; no Windows ela vem no pacote ``libusb-package``
(dependência do BrokCAM), achado aqui por :func:`usb_backend`.
"""
from __future__ import annotations

import logging
import sys
from typing import Any

log = logging.getLogger(__name__)

__all__ = ["MDX_VID", "MDX_PID", "MDX_PORT", "MDX_SIM_PORT", "is_mdx_port", "usb_backend",
           "find_devices", "open_link", "MdxConnectionError", "ZADIG_HELP"]

MDX_VID = 0x0B75           # Roland DG
MDX_PID = 0x03DB           # MDX-40A
MDX_PORT = "USB:MDX-40A"
MDX_SIM_PORT = "SIMULADOR-MDX"

ZADIG_HELP = (
    "No Windows, a MDX-40A precisa do driver WinUSB para o BrokCAM controlá-la (o driver da "
    "Roland só funciona com o VPanel). Com a máquina ligada no USB, abra o Zadig "
    "(https://zadig.akeo.ie), marque Options › List All Devices, escolha a MDX-40A "
    "(USB ID 0B75 03DB), selecione WinUSB e clique em Replace Driver. Para voltar ao VPanel, "
    "reinstale o driver da Roland. Passo a passo: docs/INSTALACAO.md.")


class MdxConnectionError(OSError):
    """Falha ao abrir a MDX-40A, com uma explicação de como resolver."""


def is_mdx_port(port: str) -> bool:
    p = (port or "").strip().upper()
    return p.startswith("USB:MDX") or p.startswith(MDX_SIM_PORT)


def usb_backend() -> Any | None:
    """Backend libusb-1.0 do pyusb (o do pacote ``libusb-package`` se existir)."""
    try:
        import libusb_package  # type: ignore[import-not-found]
        be = libusb_package.get_libusb1_backend()
        if be is not None:
            return be
    except Exception:  # noqa: BLE001 - pacote opcional fora do Windows
        pass
    try:
        import usb.backend.libusb1 as lb  # type: ignore[import-not-found]
        return lb.get_backend()
    except Exception:  # noqa: BLE001
        return None


def find_devices() -> list[tuple[str, str]]:
    """``[(porta, descrição)]`` das MDX-40A ligadas no USB (vazio se pyusb/libusb faltarem)."""
    try:
        import usb.core  # type: ignore[import-not-found]
    except Exception:  # noqa: BLE001
        return []
    be = usb_backend()
    if be is None:
        return []
    try:
        devs = list(usb.core.find(find_all=True, idVendor=MDX_VID, idProduct=MDX_PID, backend=be))
    except Exception as exc:  # noqa: BLE001
        log.debug("Busca USB da MDX falhou: %s", exc)
        return []
    out = []
    for i, _d in enumerate(devs):
        port = MDX_PORT if i == 0 else f"{MDX_PORT}#{i + 1}"
        out.append((port, "Roland MDX-40A (USB)"))
    return out


def open_link(port: str = MDX_PORT, timeout_ms: int = 2000) -> Any:
    """Abre a MDX-40A e devolve o ``MdxUSB`` do RollingMill (já com o handshake USB).

    Levanta :class:`MdxConnectionError` com instruções em PT-BR.
    """
    try:
        import usb.core  # type: ignore[import-not-found]
    except Exception as exc:  # noqa: BLE001
        raise MdxConnectionError(
            "O pacote pyusb não está instalado (necessário para a Roland MDX-40A). "
            "Instale com: pip install pyusb libusb-package") from exc
    be = usb_backend()
    if be is None:
        raise MdxConnectionError(
            "A biblioteca libusb não foi encontrada. Instale com: pip install libusb-package")
    from brokcam.machine.mdx._rollingmill.usb import MdxUSB
    try:
        return MdxUSB.discover(timeout=timeout_ms, backend=be)
    except RuntimeError as exc:
        if "not found" in str(exc):
            raise MdxConnectionError(
                "A Roland MDX-40A não foi encontrada no USB. Confira se ela está ligada, se o "
                "cabo USB está conectado e se o VPanel está fechado.") from exc
        raise MdxConnectionError(f"Falha ao abrir a MDX-40A: {exc}") from exc
    except (usb.core.USBError, NotImplementedError, ValueError) as exc:
        raise MdxConnectionError(explain_usb_error(exc)) from exc


def explain_usb_error(exc: BaseException) -> str:
    """Mensagem clara para os erros mais comuns ao abrir a máquina."""
    text = str(exc)
    low = text.lower()
    errno = getattr(exc, "errno", None)
    backend_code = getattr(exc, "backend_error_code", None)
    not_supported = ("not supported" in low or "not implemented" in low or backend_code == -12
                     or isinstance(exc, NotImplementedError))
    if sys.platform == "win32" and (not_supported or "entity not found" in low or backend_code == -5):
        return "Não foi possível abrir a MDX-40A: o Windows está usando o driver da Roland. " + ZADIG_HELP
    if "access denied" in low or "insufficient permissions" in low or errno == 13 or backend_code == -3:
        if sys.platform == "win32":
            return ("Acesso negado à MDX-40A: outro programa (VPanel ou outra janela do BrokCAM) "
                    "está usando a máquina. Feche-o e tente de novo.")
        return ("Sem permissão para acessar a MDX-40A no USB. No Linux, crie uma regra udev para "
                "0b75:03db (ou rode como administrador para testar).")
    if "busy" in low or backend_code == -6:
        return ("A MDX-40A está ocupada por outro programa (VPanel ou outra janela do BrokCAM). "
                "Feche-o e tente de novo.")
    return f"Falha de comunicação USB com a MDX-40A: {text}"
