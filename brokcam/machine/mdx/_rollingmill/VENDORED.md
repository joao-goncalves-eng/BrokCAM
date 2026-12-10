# Código de terceiros: RollingMill

Esta pasta contém módulos do **RollingMill** (<https://github.com/TeaEngineering/rollingmill>),
licença **MIT** (ver `LICENSE`, Copyright (c) 2026 Chris Shucksmith), copiados do commit
`4b9dd10c20aae6f689736837b8bbd7ac855fc316` (9 nov. 2026).

O RollingMill implementa, em Python, o protocolo USB da Roland MDX-40A obtido por engenharia
reversa do driver e do VPanel oficiais. A Roland DG **não autorizou nem aprovou** esse trabalho.
A documentação do protocolo está em `docs/` do repositório original.

Copiados: `usb.py`, `machine.py`, `cutjob.py`, `probing.py`, `sleep_inhibit.py`.
O BrokCAM usa estes módulos **sem reescrever a lógica de hardware** (que foi testada pelos
autores numa MDX-40A real); a adaptação ao BrokCAM fica em `brokcam/machine/mdx/`.

## Alterações feitas no BrokCAM

Mínimas, todas marcadas com `BrokCAM:` no código:

- `usb.py` — `MdxUSB.discover(backend=...)` repassa o backend do pyusb (no Windows, o
  libusb-1.0 do pacote `libusb-package`); `NotImplementedError` ao checar o driver de kernel
  é ignorado (não existe no Windows); leitura do número de série protegida.
- `machine.py` — o log de cada bloco enviado (`bulk_write`) passou de INFO para DEBUG.
- `sleep_inhibit.py` — no Windows, impede a suspensão do PC durante o envio
  (`SetThreadExecutionState`).

Ao atualizar a partir do original, copie os arquivos de novo e refaça estas alterações.
