# Instalação do BrokCAM

Este guia cobre todas as formas de colocar o BrokCAM para rodar: os pacotes prontos (sem
precisar de Python) e a execução direto do código-fonte, passo a passo, no Windows, no Linux e
no macOS. No fim há uma seção de [solução de problemas](#9-solução-de-problemas).

- [1. Qual opção escolher](#1-qual-opção-escolher)
- [2. Windows — instalador](#2-windows--instalador-recomendado)
- [3. Windows — versão portátil](#3-windows--versão-portátil-zip)
- [4. Linux — pacote pronto](#4-linux--pacote-pronto-targz)
- [5. Rodar a partir do código-fonte](#5-rodar-a-partir-do-código-fonte)
- [6. Primeiro uso e teste sem máquina](#6-primeiro-uso-e-teste-sem-máquina)
- [7. Conectar a máquina (drivers e permissões)](#7-conectar-a-máquina-drivers-e-permissões)
- [8. Onde ficam configurações e logs](#8-onde-ficam-configurações-e-logs)
- [9. Solução de problemas](#9-solução-de-problemas)
- [10. Desinstalar](#10-desinstalar)

---

## 1. Qual opção escolher

| Você quer… | Use | Precisa de Python? |
|---|---|---|
| Só usar o programa no Windows | [Instalador](#2-windows--instalador-recomendado) | Não |
| Usar sem instalar (pendrive, PC do laboratório) | [Versão portátil (.zip)](#3-windows--versão-portátil-zip) | Não |
| Usar no Linux | [Pacote .tar.gz](#4-linux--pacote-pronto-targz) | Não |
| Ver/alterar o código, testar a versão em desenvolvimento, usar no macOS | [Código-fonte](#5-rodar-a-partir-do-código-fonte) | Sim (3.11) |

Todos os pacotes ficam na página de
[**Releases**](https://github.com/joao-goncalves-eng/BrokCAM/releases/latest) do repositório,
na seção *Assets* de cada versão. Eles são gerados e testados automaticamente pelo GitHub
Actions a cada versão lançada.

**Requisitos de hardware:** PC de 64 bits, 4 GB de RAM (8 GB recomendado para placas grandes),
~400 MB livres em disco, tela de 1366×768 ou maior (a faixa de comandos mostra todos os rótulos a
partir de ~1536 px de largura).

---

## 2. Windows — instalador (recomendado)

Funciona no **Windows 10 e 11 de 64 bits**.

1. Em [Releases](https://github.com/joao-goncalves-eng/BrokCAM/releases/latest), baixe
   `BrokCAM-<versão>-windows-x64-instalador.exe`.
2. Dê duplo clique no arquivo baixado.
   - O instalador **não é assinado digitalmente**, então o Windows SmartScreen pode mostrar
     *"O Windows protegeu o computador"*. Clique em **Mais informações → Executar assim mesmo**.
3. Escolha **Instalar só para mim** (não pede senha de administrador) ou **para todos os
   usuários**.
4. Siga o assistente. Opções disponíveis:
   - *Criar um atalho na Área de Trabalho*;
   - *Abrir projetos .bcam com o BrokCAM* (duplo clique num projeto abre o programa).
5. No fim, marque *Executar BrokCAM*. Depois disso ele fica no **Menu Iniciar**.

**Atualizar:** baixe o instalador da versão nova e rode por cima — não precisa desinstalar antes.
Suas preferências, biblioteca de ferramentas e presets são mantidos.

---

## 3. Windows — versão portátil (.zip)

1. Baixe `BrokCAM-<versão>-windows-x64.zip` em
   [Releases](https://github.com/joao-goncalves-eng/BrokCAM/releases/latest).
2. Clique com o botão direito no `.zip` → **Extrair tudo…** (não rode de dentro do `.zip`, o
   Windows não extrai as bibliotecas e o programa não abre).
3. Abra a pasta extraída e dê duplo clique em **`BrokCAM\BrokCAM.exe`**.

A pasta pode ficar em qualquer lugar (inclusive num pendrive). Para ter um atalho, clique com o
botão direito em `BrokCAM.exe` → *Mostrar mais opções → Enviar para → Área de trabalho*.

> As preferências da versão portátil também ficam em `%APPDATA%\BrokCAM` (não na pasta do
> programa). Veja a [seção 8](#8-onde-ficam-configurações-e-logs).

---

## 4. Linux — pacote pronto (.tar.gz)

Gerado no Ubuntu 24.04 (x86-64). Deve funcionar em distribuições com **glibc 2.39 ou mais nova**
(Ubuntu 24.04+, Debian 13+, Fedora 40+, Linux Mint 22+…). Em distribuições mais antigas, use o
[código-fonte](#53-linux).

```bash
# 1. Baixe BrokCAM-<versão>-linux-x64.tar.gz em Releases e extraia
tar -xzf BrokCAM-*-linux-x64.tar.gz

# 2. Abra
./BrokCAM/BrokCAM

# 3. (opcional) Crie o atalho no menu de aplicativos, com ícone
./BrokCAM/instalar-atalho.sh
```

Se aparecer um erro sobre o plugin `xcb` do Qt, instale as bibliotecas de janela do sistema:

```bash
sudo apt install libxcb-cursor0 libxkbcommon-x11-0 libegl1      # Debian/Ubuntu/Mint
sudo dnf install xcb-util-cursor libxkbcommon-x11 mesa-libEGL    # Fedora
```

Para usar a porta serial, veja [Linux: permissão da porta serial](#linux-permissão-da-porta-serial).

---

## 5. Rodar a partir do código-fonte

Rodar pelo código é útil para acompanhar a versão em desenvolvimento (ramo `main`), estudar ou
modificar o programa, e para sistemas sem pacote pronto (macOS, Linux antigo).

### 5.1 Requisitos

| Item | Versão | Observação |
|---|---|---|
| **Python** | **3.11** (recomendado) | A suíte de testes também passa no 3.13. Precisa ser 64 bits. |
| Git | qualquer | Opcional — dá para baixar o código como `.zip`. |
| Bibliotecas Python | ver `requirements.txt` | PySide6 ≥ 6.6, shapely ≥ 2.0, numpy ≥ 1.26, pyserial ≥ 3.5, pyusb ≥ 1.2 e libusb-package (Roland MDX-40A), pytest |

As dependências são instaladas num **ambiente virtual** (`.venv`) dentro da pasta do projeto: não
mexem no Python do sistema e podem ser apagadas a qualquer momento junto com a pasta `.venv`.

Estrutura relevante da pasta raiz:

| Arquivo | Para que serve |
|---|---|
| `run.py` | Ponto de entrada: `python run.py [arquivos…]` |
| `requirements.txt` | Dependências para rodar e testar |
| `requirements-build.txt` | Dependência extra para gerar o executável (PyInstaller) |
| `BrokCAM.bat` / `BrokCAM.sh` | Abrem o programa usando o `.venv` (Windows / Linux e macOS) |
| `CriarAtalho.bat` | Cria atalhos com ícone na Área de Trabalho e no Menu Iniciar (Windows) |
| `InstalarDriverMDX.bat` | Instala (ou, com `remover`, desinstala) o driver WinUSB da Roland MDX-40A |
| `tools/instalar_linux.sh` | Cria o atalho no menu de aplicativos (Linux) |
| `GerarExecutavel.bat` | Gera o executável, o `.zip` portátil e o instalador (Windows) |
| `BrokCAM.spec`, `installer/BrokCAM.iss` | Receitas do PyInstaller e do Inno Setup |

### 5.2 Windows

**1. Instale o Python 3.11 (64 bits)**

- Baixe em <https://www.python.org/downloads/windows/> o *Windows installer (64-bit)* da
  versão 3.11 mais recente — ou, no terminal: `winget install Python.Python.3.11`.
- No instalador, **marque "Add python.exe to PATH"** e deixe marcado o *py launcher*.
- Confira num terminal novo (PowerShell):

  ```powershell
  py -3.11 --version        # deve mostrar Python 3.11.x
  ```

  > Use `py -3.11` em vez de `python`: se você tem Inkscape, GIMP, MSYS2 etc., o `python` do PATH
  > pode ser o Python embutido deles (sem `pip`), e a instalação falha de forma confusa.

**2. Baixe o código**

Com Git (permite atualizar depois com `git pull`):

```powershell
cd $HOME\Documents
git clone https://github.com/joao-goncalves-eng/BrokCAM.git
cd BrokCAM
```

Sem Git: na página do repositório clique em **Code → Download ZIP**, extraia e abra um
PowerShell dentro da pasta extraída (na pasta, *Shift + botão direito → Abrir no Terminal*).

**3. Crie o ambiente virtual e instale as dependências**

```powershell
py -3.11 -m venv .venv
.venv\Scripts\python.exe -m pip install --upgrade pip
.venv\Scripts\python.exe -m pip install -r requirements.txt
```

O download do PySide6 tem ~150 MB; a instalação leva de 1 a 5 minutos.

**4. Abra o BrokCAM**

```powershell
.venv\Scripts\python.exe run.py
```

Você também pode passar arquivos para abrir direto: `.venv\Scripts\python.exe run.py placa-F_Cu.gbr placa.drl`.

**5. Atalhos para o dia a dia**

- **`BrokCAM.bat`** — duplo clique abre o programa sem janela de console.
- **`CriarAtalho.bat`** — rode uma vez para criar atalhos com o ícone do BrokCAM na Área de
  Trabalho e no Menu Iniciar (apontando para esta pasta).

> Não precisa "ativar" o ambiente (`Activate.ps1`): os comandos acima chamam o Python do `.venv`
> pelo caminho completo, o que evita o erro de *política de execução* do PowerShell.

### 5.3 Linux

Testado no Ubuntu 24.04; os passos são equivalentes em outras distribuições.

**1. Python, venv e bibliotecas de janela do Qt**

```bash
# Debian / Ubuntu / Mint
sudo apt update
sudo apt install python3 python3-venv python3-pip git \
                 libxcb-cursor0 libxkbcommon-x11-0 libegl1 libgl1 libfontconfig1

# Fedora
sudo dnf install python3 python3-pip git xcb-util-cursor libxkbcommon-x11 mesa-libEGL

# Arch / Manjaro
sudo pacman -S python python-pip git xcb-util-cursor libxkbcommon-x11
```

Confira a versão com `python3 --version` (3.11 ou mais nova). Se o Python da distribuição for
mais antigo que 3.11, instale um mais novo (pelo `deadsnakes` no Ubuntu, pelo
[uv](https://docs.astral.sh/uv/) ou pelo `pyenv`).

**2. Código, ambiente e dependências**

```bash
git clone https://github.com/joao-goncalves-eng/BrokCAM.git
cd BrokCAM
python3 -m venv .venv
.venv/bin/python -m pip install --upgrade pip
.venv/bin/python -m pip install -r requirements.txt
```

**3. Abrir**

```bash
.venv/bin/python run.py          # ou: ./BrokCAM.sh
```

**4. Atalho no menu (opcional)**

```bash
sh tools/instalar_linux.sh       # cria ~/.local/share/applications/brokcam.desktop
```

**5. Porta serial:** veja [Linux: permissão da porta serial](#linux-permissão-da-porta-serial).

### 5.4 macOS

> O macOS **ainda não foi testado** pelo autor. Como o BrokCAM usa só bibliotecas
> multiplataforma (Qt, shapely, numpy, pyserial), deve funcionar — relatos são bem-vindos nas
> [Issues](https://github.com/joao-goncalves-eng/BrokCAM/issues).

```bash
# Python 3.11 pelo Homebrew (https://brew.sh) — ou o instalador de python.org
brew install python@3.11 git

git clone https://github.com/joao-goncalves-eng/BrokCAM.git
cd BrokCAM
python3.11 -m venv .venv
.venv/bin/python -m pip install --upgrade pip
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python run.py          # ou: ./BrokCAM.sh
```

As portas USB aparecem como `/dev/cu.usbserial-…` ou `/dev/cu.wchusbserial…`. Placas com CH340
em macOS antigos podem precisar do driver do fabricante (WCH).

### 5.5 Atualizar o código-fonte

```bash
git pull
# Windows
.venv\Scripts\python.exe -m pip install -r requirements.txt
# Linux / macOS
.venv/bin/python -m pip install -r requirements.txt
```

Rodar o `pip install` de novo só baixa algo se o `requirements.txt` mudou. Para voltar a uma
versão lançada: `git checkout v0.4.1` (e `git checkout main` para voltar ao desenvolvimento).

Se o ambiente estragar (atualização do Python, erro estranho de importação), apague a pasta
`.venv` e repita o passo de criação do ambiente.

### 5.6 Rodar os testes

A suíte tem ~350 testes (parsers, CAM, G-code, controlador GRBL no simulador e interface em modo
sem tela) e leva de 4 a 6 minutos.

```powershell
# Windows (PowerShell)
$env:QT_QPA_PLATFORM = "offscreen"
.venv\Scripts\python.exe -m pytest -q --ignore=tests/test_ui_screenshots.py
```

```bash
# Linux / macOS
QT_QPA_PLATFORM=offscreen .venv/bin/python -m pytest -q --ignore=tests/test_ui_screenshots.py
```

Um arquivo só: `… -m pytest -q tests/test_cam.py`. Os testes de interface usam uma pasta de
configuração temporária, sem tocar nas suas preferências.

### 5.7 Gerar o executável e o instalador

**Windows:** com o `.venv` criado, dê duplo clique em **`GerarExecutavel.bat`**. Ele:

1. instala o PyInstaller no `.venv` (se faltar);
2. gera `dist\BrokCAM\BrokCAM.exe` (pasta única, sem console);
3. testa o executável (`BrokCAM.exe --smoke-test` abre o exemplo e fecha; erro = código ≠ 0);
4. cria o portátil `dist\BrokCAM-<versão>-windows-x64.zip`;
5. se o [Inno Setup 6](https://jrsoftware.org/isdl.php) estiver instalado, cria também
   `dist\BrokCAM-<versão>-windows-x64-instalador.exe`.

**Linux:**

```bash
.venv/bin/python -m pip install -r requirements-build.txt
.venv/bin/python -m PyInstaller --noconfirm --clean BrokCAM.spec
QT_QPA_PLATFORM=offscreen dist/BrokCAM/BrokCAM --smoke-test && echo ok
```

Para publicar uma versão (o GitHub gera e testa todos os pacotes sozinho), veja
[VERSIONAMENTO.md](VERSIONAMENTO.md#como-lançar-uma-versão).

---

## 6. Primeiro uso e teste sem máquina

1. Na tela inicial, clique em **Abrir exemplo**: carrega uma placa de teste (cobre dos dois
   lados, contorno e furos).
2. Para um roteiro guiado: *Operações → Assistente "Gerber → GRBL em 4 passos"*.
3. Para testar a parte da máquina **sem hardware**, vá ao espaço **Máquina**, escolha a porta
   **`SIMULADOR`** (ou **`SIMULADOR-DLC32`**, que imita uma MKS DLC32) e clique em *Conectar*.
   O simulador responde como um GRBL 1.1 real: jog, homing, alarmes, sonda e envio de programa.
   A porta **`SIMULADOR-MDX`** simula uma Roland MDX-40A (seção 7).

---

## 7. Conectar a máquina (drivers e permissões)

O BrokCAM conversa com placas **GRBL 1.1** (Arduino + CNC Shield, MKS DLC32/Grbl_Esp32 etc.)
pela **USB (serial, 115200 baud)** ou pelo **WiFi** (`tcp://192.168.4.1:23`).

### Windows: driver USB

| Chip USB da placa | Aparece como | Driver |
|---|---|---|
| CH340 / CH341 (MKS DLC32, Arduino clone) | `USB-SERIAL CH340 (COMx)` | Geralmente instalado pelo Windows Update; se não, baixe no site da WCH |
| CP2102 (ESP32 DevKit) | `Silicon Labs CP210x (COMx)` | Driver da Silicon Labs |
| ATmega16U2 (Arduino Uno original) | `Arduino Uno (COMx)` | Já incluso no Windows |

Para descobrir a porta: *Gerenciador de Dispositivos → Portas (COM e LPT)*. Portas COM de
**Bluetooth** também aparecem na lista — não são a máquina.

### Linux: permissão da porta serial

A placa aparece como `/dev/ttyUSB0` (CH340/CP2102) ou `/dev/ttyACM0` (Arduino original). Por
padrão só o grupo `dialout` (Debian/Ubuntu/Fedora) ou `uucp` (Arch) pode usá-la:

```bash
sudo usermod -aG dialout $USER     # Arch: sudo usermod -aG uucp $USER
```

**Saia da sessão e entre de novo** (ou reinicie) para valer. No Ubuntu, se a porta CH340 aparece e
some em seguida, remova o pacote `brltty`, que a confunde com um display braille:
`sudo apt remove brltty`.

### WiFi (MKS DLC32 / Grbl_Esp32)

Conecte o PC à rede da placa (ou a placa à sua rede) e digite o endereço no campo de porta, por
exemplo `tcp://192.168.4.1:23`.

> ⚠️ Envio de programa, sonda e heightmap foram validados no simulador. Faça o primeiro corte
> numa sobra de placa, com a mão perto do botão de emergência.

### Roland MDX-40A (USB, driver WinUSB)

A MDX-40A **não é uma porta COM**: o Windows a reconhece como **impressora USB** (driver
`usbprint`, que já vem no Windows — não é preciso baixar nada da Roland), e só o VPanel sabe usá-la
assim. O BrokCAM fala com ela diretamente pelo USB (protocolo do projeto
[RollingMill](https://github.com/TeaEngineering/rollingmill), MIT), e para isso a máquina precisa
do driver **WinUSB** — que também já vem no Windows 10/11. O BrokCAM troca o driver sozinho:

1. Feche o VPanel. Ligue a MDX-40A e conecte o cabo USB.
2. Instale o driver de um destes jeitos (todos pedem permissão de administrador):
   - **Instalador do BrokCAM:** marque *Instalar o driver USB da Roland MDX-40A* na tela de
     tarefas adicionais;
   - **Pelo próprio BrokCAM:** tente conectar em `USB:MDX-40A`; sem o driver, aparece o botão
     **Instalar driver**;
   - **Pelo código-fonte:** dê dois cliques em `InstalarDriverMDX.bat`, na pasta do BrokCAM.
3. No BrokCAM, espaço **Máquina**: clique em ↻ para atualizar as portas, escolha
   **`USB:MDX-40A`** e clique em *Conectar*. O baud é ignorado.

Como funciona (`tools/instalar_driver_mdx.ps1`, a mesma técnica do Zadig/libwdi): o script gera um
pacote de driver mínimo que só aponta para o `winusb.inf` do Windows, assina o catálogo com um
certificado criado **no próprio PC** — cuja chave privada é apagada logo em seguida, então ele não
serve para assinar mais nada —, instala o pacote (`pnputil`) e liga a MDX-40A a ele. O log fica
em `%TEMP%\brokcam-driver-mdx.log`.

**Para voltar ao VPanel:** rode `InstalarDriverMDX.bat remover` (ou desinstale o BrokCAM, se o
driver foi instalado pelo instalador). O script apaga o pacote e o certificado e a máquina volta
ao driver de impressora do Windows. As duas coisas não funcionam ao mesmo tempo: enquanto o WinUSB
estiver em uso o VPanel diz que a máquina não foi encontrada.

**Alternativa — Zadig:** baixe em <https://zadig.akeo.ie>, marque *Options › List All Devices*,
escolha a MDX-40A (USB ID **`0B75` `03DB`**), selecione **WinUSB** e clique em **Replace Driver**.

No **Linux** não há driver para trocar: só a permissão do USB. Crie
`/etc/udev/rules.d/60-roland-mdx.rules` com
`SUBSYSTEM=="usb", ATTRS{idVendor}=="0b75", ATTRS{idProduct}=="03db", MODE="0666"` e reconecte
o cabo.

O que muda no BrokCAM com a MDX-40A conectada:

- O programa continua sendo gerado em G-code GRBL e é **convertido no envio** para o "NC Code"
  da Roland (`%` no início, `M02` no fim, códigos com dois dígitos, sempre ponto decimal,
  `G04` em milissegundos, RPM de 4500 a 15000). Comandos que não existem na MDX (`$`, `G38.2`,
  `M4`…) impedem o envio com o número da linha.
- Na primeira conexão, se a máquina estiver no modo **RML-1**, o BrokCAM pergunta se pode
  gravar o modo **NC Code** (sem ele a MDX trava ao receber G-code).
- O zero de trabalho é a origem **G54** da máquina (X0/Y0/Z0, Zero XY, Zero XYZ e o botão
  **Sensor Z0**, que usa o sensor da Roland).
- As **trocas de ferramenta** dividem o programa em partes: a máquina termina uma parte, o
  BrokCAM mostra a pausa e só envia a próxima quando você clica em *Retomar*.
- O botão **Home** vira **Vista** (leva a mesa para a frente). Não existem na MDX: `$$`, console
  de comandos, homing pelo USB, heightmap e macros.
- *Salvar G-code* tem o tipo **"NC Code para Roland MDX-40A / VPanel"**, para gerar um arquivo
  que o VPanel também aceita.

> ⚠️ O suporte à MDX-40A foi testado com o simulador `SIMULADOR-MDX` e se apoia num protocolo
> obtido por engenharia reversa (não autorizado pela Roland), testado pelos autores do RollingMill
> numa MDX-40A real. Faça o primeiro teste **sem fresa** (ou com a fresa bem acima da peça) e com
> a mão no botão de parada da máquina. A pausa no meio de um corte pode fazer a MDX acender a
> luz VIEW (ela fica sem blocos); prefira *Parar*.

---

## 8. Onde ficam configurações e logs

| Sistema | Pasta |
|---|---|
| Windows | `%APPDATA%\BrokCAM` (ex.: `C:\Users\<você>\AppData\Roaming\BrokCAM`) |
| Linux | `~/.config/BrokCAM` (ou `$XDG_CONFIG_HOME/BrokCAM`) |
| macOS | `~/.config/BrokCAM` |

Lá ficam as preferências, a biblioteca de ferramentas, os presets e a subpasta **`logs/`**
(`brokcam.log` e, se o programa não conseguir iniciar, `brokcam-crash.log`). Anexe esses logs
ao relatar um problema.

Para usar uma pasta de configuração diferente (por exemplo, testar sem mexer nas suas
preferências), defina a variável `BROKCAM_CONFIG_DIR` antes de abrir o programa. Configurações
do nome antigo do programa (TraceCAM) são migradas automaticamente na primeira execução.

---

## 9. Solução de problemas

| Sintoma | Causa provável | O que fazer |
|---|---|---|
| *"O Windows protegeu o computador"* | Executável sem assinatura digital | *Mais informações → Executar assim mesmo* |
| Antivírus apaga ou bloqueia o `BrokCAM.exe` | Falso positivo comum em programas feitos com PyInstaller | Restaure da quarentena e adicione exceção; confira o arquivo com `SHA256SUMS.txt` da release |
| Versão portátil não abre / falta DLL | Rodou de dentro do `.zip` | Extraia tudo antes (*Extrair tudo…*) |
| `'python' não é reconhecido…` | Python não está no PATH | Use `py -3.11 …`, ou reinstale o Python marcando *Add python.exe to PATH* |
| `No module named pip` / `venv` falha no Windows | O `python` do PATH é o do Inkscape/GIMP/MSYS2 | Use `py -3.11 -m venv .venv` |
| `… cannot be loaded because running scripts is disabled` | Política de execução do PowerShell ao ativar o venv | Não precisa ativar: chame `.venv\Scripts\python.exe` direto |
| `pip` não encontra `PySide6` | Python 32 bits, ou versão muito nova/velha | Instale o Python **3.11 64 bits** e recrie o `.venv` |
| `ModuleNotFoundError: No module named 'brokcam'` | Rodou `run.py` de outra pasta com outro Python | Rode a partir da pasta do projeto com o Python do `.venv` |
| Linux: `Could not load the Qt platform plugin "xcb"` | Faltam bibliotecas de janela | `sudo apt install libxcb-cursor0 libxkbcommon-x11-0 libegl1` |
| Linux: `Permission denied: '/dev/ttyUSB0'` | Usuário fora do grupo `dialout` | `sudo usermod -aG dialout $USER` e entre de novo na sessão |
| Porta da máquina não aparece na lista | Driver ausente ou cabo só de energia | Instale o driver (seção 7), troque o cabo USB, confira no Gerenciador de Dispositivos |
| *"Acesso negado"* ao conectar | Outro programa está usando a porta (Candle, IDE do Arduino, outra janela do BrokCAM) | Feche o outro programa e conecte de novo |
| MDX-40A: *"falta o driver WinUSB"* / *"Operation not supported"* | O Windows usa a máquina como impressora (`usbprint`) | Botão **Instalar driver** ou `InstalarDriverMDX.bat` (seção 7, Roland MDX-40A) |
| MDX-40A: `USB:MDX-40A` não aparece na lista | Máquina desligada, cabo, ou faltam `pyusb`/`libusb-package` (rodando pelo código) | Ligue a máquina, clique em ↻; pelo código: `.venv\Scripts\python.exe -m pip install -r requirements.txt` |
| MDX-40A acende a luz VIEW e para | Programa sem fim (`M02`) ou envio pausado no meio de um corte | Segure o botão VIEW da máquina para liberar; envie o programa de novo |
| Canvas preto, piscando ou programa fecha ao abrir arquivo | Driver de vídeo com OpenGL problemático (máquina virtual, Área de Trabalho Remota, driver antigo) | *Preferências* → desmarque **Aceleração OpenGL no canvas** |
| Texto aparece como quadradinhos (modo sem tela) | Qt sem acesso às fontes | Windows: `$env:QT_QPA_FONTDIR="C:\Windows\Fonts"`; Linux: instale `fonts-dejavu-core` |
| Erro inesperado durante o uso | Bug | O BrokCAM mostra os detalhes e continua; salve o projeto e abra uma [Issue](https://github.com/joao-goncalves-eng/BrokCAM/issues) com o `brokcam.log` |

---

## 10. Desinstalar

- **Instalador (Windows):** *Configurações → Aplicativos → BrokCAM → Desinstalar*.
- **Portátil / Linux:** apague a pasta do programa (no Linux, rode antes
  `./BrokCAM/instalar-atalho.sh --remover` se criou o atalho).
- **Código-fonte:** apague a pasta do repositório (o `.venv` está dentro dela).

As configurações pessoais (seção 8) não são apagadas automaticamente — apague a pasta
`BrokCAM` correspondente se quiser remover tudo.
