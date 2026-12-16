# Histórico de versões

Todas as mudanças relevantes do BrokCAM ficam registradas aqui.
O formato segue o [Keep a Changelog](https://keepachangelog.com/pt-BR/1.1.0/) e o projeto
usa [Versionamento Semântico](https://semver.org/lang/pt-BR/) — veja
[docs/VERSIONAMENTO.md](docs/VERSIONAMENTO.md).

## [Não lançado]

## [0.5.1] — 2026-12-16

Quem tem a 0.5.0 precisa instalar esta versão uma vez à mão; daqui em diante o BrokCAM avisa e se
atualiza sozinho.

### Adicionado
- **Atualização automática.** Ao abrir, o BrokCAM consulta as releases do GitHub em segundo plano e,
  se houver versão mais nova, mostra as novidades e oferece *Atualizar agora*: baixa o instalador,
  confere o SHA-256 com o `SHA256SUMS.txt` da release, fecha, instala em silêncio e reabre o
  programa (`/RELAUNCH=1` no instalador). Na versão portátil, no Linux ou pelo código-fonte, abre a
  página da versão. *Ajuda › Procurar atualizações…* faz a consulta à mão; *Preferências ›
  Atualizações* liga/desliga a consulta ao abrir e as versões beta; *Pular esta versão* para de
  avisar sobre aquela versão. Lógica em `brokcam/update.py` (sem Qt), interface em
  `brokcam/ui/updater.py`.

## [0.5.0] — 2026-12-16

Primeira versão estável da série 0.5: tudo o que veio na 0.5.0-beta.1 (Roland MDX-40A pelo USB,
Frame, Parar como no VPanel, driver WinUSB) mais os itens abaixo. O fluxo completo foi conferido
cortando uma placa real numa MDX-40A.

### Adicionado
- **Nomes padronizados dos caminhos e G-codes** (`brokcam/gcode/naming.py`). Cada caminho recebe
  um número na ordem de usinagem — isolamento, limpeza, furos do menor para o maior, outros e o
  recorte por último — e um nome montado por um padrão configurável (padrão
  `{n}_{op}_{ferramenta}`, ex.: `03_furo_broca0,9mm`). O nome aparece na árvore do projeto, a
  árvore e o *Programa completo* seguem essa ordem e *Salvar G-codes…* grava os arquivos com esses
  nomes (`03_furo_broca0-9mm.nc`). Ao salvar o projeto inteiro, grava também `00_teste-borda.nc`,
  o contorno da área com a ferramenta acima da placa. Tudo em *Preferências › Nomes dos caminhos e
  G-codes* (campos `{n}`, `{op}`, `{ferramenta}`, `{diametro}`, `{camada}`, `{projeto}`, palavra de
  cada operação, furar antes de isolar, arquivo 00). Os nomes são derivados: o `.bcam` continua
  guardando o nome original e desligar a opção volta aos nomes antigos.
- **Temas novos:** *FIAP* (grafite quase preto com destaque fúcsia) e *FIAP claro*, *Floresta*
  (verde), *Oceano* (turquesa), *Nebulosa* (roxo) e *Areia* (claro de tom quente), em
  *Exibir › Aparência* e nas Preferências. Novas cores de destaque: Fúcsia (FIAP), Turquesa,
  Lima e Coral. Todos com contraste AA (4,5:1) em todo texto, como os temas que já existiam.

## [0.5.0-beta.1] — 2026-12-12

### Adicionado
- **Roland MDX-40A pelo USB (experimental).** A máquina aparece como `USB:MDX-40A` na lista de
  portas e o BrokCAM escolhe o controle certo pela porta (`brokcam/machine/hub.py`): DRO, jog,
  zerar X/Y/Z (origem G54 gravada na máquina), ir para coordenada, spindle, overrides de avanço e
  spindle, **sensor Z0** da Roland, parar e envio de programa. O G-code GRBL é convertido no envio
  para o NC Code da Roland (`brokcam/gcode/roland.py`) e as trocas de ferramenta (M0) dividem o
  programa em partes enviadas uma de cada vez. Se a máquina estiver no modo RML-1, o BrokCAM
  oferece gravar o modo NC Code. A aba *Config. máquina* ganha uma página da MDX-40A.
  Protocolo USB do projeto [RollingMill](https://github.com/TeaEngineering/rollingmill) (MIT),
  em `brokcam/machine/mdx/_rollingmill/`. No Windows precisa do driver WinUSB (ver abaixo).
- **Driver WinUSB da MDX-40A sem baixar nada** (`tools/instalar_driver_mdx.ps1`,
  `InstalarDriverMDX.bat`): liga a máquina ao WinUSB do próprio Windows no lugar do driver de
  impressora (`usbprint`), com catálogo assinado por um certificado local (chave privada apagada)
  e opção `remover` para voltar ao VPanel. Também como tarefa opcional do instalador e como botão
  **Instalar driver** quando a conexão falha por falta dele. Testado numa MDX-40A real no
  Windows 10: conexão, leitura de estado, origem G54, modo e sensor Z0.
- Máquina virtual **`SIMULADOR-MDX`** para testar a MDX-40A sem hardware.
- *Salvar G-code* com o tipo **"NC Code para Roland MDX-40A / VPanel"**.
- **Frame (contorno da área)**, como o do RDWorks: botão *Frame (contorno)…* no painel *Controle
  e jog*. A máquina percorre o retângulo do trabalho com a ferramenta no Z seguro e o spindle
  desligado, para conferir a posição da placa antes de usinar. O retângulo vem dos movimentos de
  corte do programa carregado (ignora os rápidos) ou do contorno da placa do projeto; opções de
  margem, altura, velocidade, pausa nos cantos e voltas, com o tamanho mostrado antes de executar
  e aviso se sair do curso ($130–$132). Funciona na DLC32/GRBL e na MDX-40A (sem spindle a MDX usa
  G0, porque G1 com o spindle desligado para a máquina com erro). Pausar/Parar funcionam durante o
  contorno. Módulo puro `brokcam/gcode/frame.py`.
- **Parar como no VPanel:** o botão *Parar* pausa a máquina NA HORA (feed hold) e pergunta se quer
  interromper. *Continuar* retoma do mesmo ponto, sem erro; *Parar o trabalho* faz a parada segura
  de antes (sem ALARM:3).
- **MDX-40A: pausa instantânea (experimental, desligada por padrão).** Opção no painel Programa que
  manda o comando de pausa do NC da Roland (`0x03f0`/`0x03f1`, da tabela "incerta" do RollingMill)
  para parar no meio do bloco. Proteção: se a origem G54 mudar ao pausar, a máquina para e a opção é
  desligada. Sem a opção, a pausa da MDX continua terminando o bloco atual.

### Alterado
- Novas dependências: `pyusb` e `libusb-package` (biblioteca libusb-1.0, incluída no executável).

### Corrigido
- **Projeto que não carregava as camadas** (painel Projeto vazio) quando aberto de outra pasta — um
  backup, outro PC ou outro usuário do Windows — porque o `.bcam` guardava só o caminho dos arquivos
  Gerber/Excellon. Agora o projeto guarda também uma cópia das camadas já interpretadas e abre mesmo
  sem os arquivos; o BrokCAM procura primeiro o arquivo pelo caminho relativo e pelo nome na pasta do
  projeto. Em projetos antigos (sem a cópia) oferece **Procurar pasta…** e acha os arquivos pelo nome.
- **Janela maximizada maior que a tela** em telas escaladas (ex.: 1920×1080 a 125 % = 1536×864): a
  soma dos tamanhos mínimos (faixa com rótulos ~1400 px, tela de boas-vindas 330 px de altura, painel
  G-code 580 px de largura…) passava da área útil. Os mínimos caíram para ~700×480: a faixa vira só
  ícones quando falta espaço, a tela inicial e os painéis do rodapé (Log, G-code, Console, Ajustes $$)
  podem encolher, e a barra do G-code fica só com ícones quando estreita.
- **Painel de baixo travava cedo** ao arrastar para aumentar (a área de desenho não encolhia abaixo de
  330 px): agora o rodapé cresce até sobrar ~140 px para o desenho.
- A janela abre com um tamanho que cabe na tela atual (maximizada na 1ª vez em telas pequenas) e
  guarda "maximizada" + o retângulo normal, no lugar de restaurar às cegas a geometria salva.

### Adicionado (interface)
- **Botão Simular alterna:** Simular → **Pausar** (⏸) → **Continuar**; no fim da simulação volta a
  Simular e recomeça do início (Ctrl+R faz o mesmo). A barra flutuante da simulação não fica mais
  escondida embaixo da barra de zoom.
- **Frame mais fácil de achar:** na setinha do botão **Enviar** (grupo Saída), no menu **Máquina** e
  pelo atalho **Ctrl+Shift+F**; abre o espaço Máquina e o diálogo do contorno (precisa estar conectado).
- Menu **Janelas** na barra de menus (também em *Exibir*): liga/desliga qualquer painel dos dois
  espaços. Abrir um painel da máquina estando no Preparar troca para o espaço Máquina (antes esses
  itens ficavam desabilitados); um painel tirado da janela por um layout volta encaixado.

## [0.4.1] — 2026-12-09

### Adicionado
- **Releases automáticas no GitHub:** a cada tag `vX.Y.Z` o GitHub Actions roda os testes, gera e
  testa os pacotes e publica a release com notas tiradas deste arquivo
  (`.github/workflows/release.yml`, `tools/notas_release.py`).
- **Instalador para Windows** (`BrokCAM-<versão>-windows-x64-instalador.exe`, Inno Setup):
  instala sem pedir administrador (ou para todos os usuários), cria atalhos no Menu Iniciar e,
  opcionalmente, na Área de Trabalho, associa projetos `.bcam` e atualiza por cima da versão
  anterior. `GerarExecutavel.bat` também gera o instalador quando o Inno Setup 6 está instalado.
- **Pacote para Linux** (`BrokCAM-<versão>-linux-x64.tar.gz`) com `instalar-atalho.sh`, que cria
  o atalho no menu de aplicativos; `BrokCAM.sh` abre o programa a partir do código no Linux/macOS.
- **Guia de instalação** completo ([docs/INSTALACAO.md](docs/INSTALACAO.md)): pacotes prontos,
  execução a partir do código no Windows, Linux e macOS, drivers USB, permissão da porta serial,
  testes, geração do executável e solução de problemas.

## [0.4.0] — 2026-11-11

### Adicionado
- **Executável para Windows** (`GerarExecutavel.bat` → `dist\BrokCAM\BrokCAM.exe` e
  `dist\BrokCAM-0.4.0-windows-x64.zip`): roda sem instalar Python, com ícone e versão no
  arquivo. O build é testado sozinho (`BrokCAM.exe --smoke-test` abre o exemplo e fecha).
- **Furação — escolher a broca de cada diâmetro** (fluxo do FlatCAM): nova *Associação de
  diâmetros → Escolher a broca de cada diâmetro*. Na tabela *Diâmetros de furo* selecione vários
  diâmetros (Ctrl/Shift+clique) e use *Atribuir broca aos selecionados* (brocas da lista, outro
  diâmetro, o próprio diâmetro, fresar com a fresa de topo ou automático). *Gerar caminho* faz
  tudo num só G-code, com uma pausa de troca por broca. A escolha fica em `bit_map`
  (`0,79=0,8; 1,02=1; 3,2=fresa`), marcada com ✎ na coluna *Broca*; diâmetros sem escolha seguem
  a regra da lista de brocas. *Gerar os N diâmetros num G-code* gera só os selecionados.
- **Abrir G-code como caminhos editáveis** (*Arquivo → Importar G-code como caminhos…*,
  Ctrl+Shift+O; também ao abrir/arrastar `.nc`): cada arquivo vira um caminho + uma camada de
  geometria (vários arquivos = um grupo). Reconhece trocas de ferramenta, furos (inclusive em
  bicadas e ciclos G81/G83), passadas repetidas (viram multiprofundidade), arcos, polegadas e
  laser; lê Ø/formato da ferramenta dos comentários do BrokCAM/FlatCAM. Sem editar, o envio usa o
  texto original; a tabela *Ferramentas e cortes* do inspetor muda Ø, Z, avanços e rotação
  (Ctrl+Z desfaz) e o G-code passa a ser gerado pelo pós-processador. Salvo no `.bcam`.
  Opções em *Preferências → Importar G-code*. O antigo "só visualizar/enviar" continua em
  *Arquivo → Abrir G-code só para visualizar/enviar…* e no botão *Abrir…* do painel G-code.
- **Interface estilo CAD (Fusion 360 / Inventor):** temas *Grafite*, *Azul-aço* e *Meia-noite*
  além de Claro/Escuro (cinzas neutros redesenhados) e Alto contraste; **cor de destaque**
  (11 cores ou personalizada, sempre ajustada para AA); **fundo em degradê** no canvas e na tela
  inicial; **ícones coloridos**; **cantos** (suaves/arredondados/retos) e **densidade**
  (confortável/compacta). Menu *Exibir → Aparência* e botão de aparência na faixa de comandos.
- **Ícone do aplicativo:** B chanfrado (peça usinada) sobre placa de cobre, com o vão de baixo
  como furo metalizado. Na janela, na barra de tarefas, na tela inicial e em *Sobre*;
  `brokcam/ui/assets/brokcam.ico` (16–256 px, com versão própria para 16–24 px) gerado dos SVGs
  por `tools/make_app_icon.py`. **CriarAtalho.bat** cria atalhos com o ícone na Área de
  Trabalho e no Menu Iniciar.
- Seletor *Preparar/Máquina* no início da faixa (como o seletor de espaço do Fusion) e títulos
  dos painéis em versalete.

### Corrigido
- Caixas de seleção dos formulários apareciam com uma borda de foco em volta do campo inteiro.
- Ícones de botões principais (*Abrir arquivos…*, *Conectar*, *Iniciar*) sem a cor de texto do
  botão.

## [0.3.0] — 2026-10-30

Primeira versão publicada no GitHub.

### Adicionado
- **Furação por diâmetro:** cada diâmetro de furo ganha cor própria no canvas (furo desenhado
  no tamanho real) e uma tabela *Diâmetros de furo* no inspetor (cor · Ø · ferramenta de origem ·
  nº de furos). Clicar numa linha destaca só aqueles furos.
- *Programas gerados → Um trabalho separado por broca*: um caminho e um G-code sem pausas de
  troca por broca; botões *Gerar um G-code por broca* e *Gerar só este diâmetro*.
- *Arquivo → Salvar G-codes de vários caminhos…* (Ctrl+Shift+E): grava um `.nc` por caminho
  com nomes seguros para cartão SD/Candle (ex.: `Furacao_0-8mm_T2_18_furos.nc`).
- Repositório Git, licença MIT, este histórico e o guia de versionamento.

### Alterado
- **Fresa em V:** o Z de corte passa a ser calculado automaticamente a partir da *Largura do
  sulco*, `Z = −(largura − ponta) / (2·tan(ângulo/2))`, e fica travado no Isolamento, na
  Limpeza de cobre e na Biblioteca de ferramentas. Ao voltar para fresa de topo o Z volta a ser
  editável.

### Corrigido
- Z da fresa em V sem limite inferior (podia atravessar a placa): agora limitado entre −0,04 mm
  (atravessa os 35 µm de cobre) e −10 mm, com aviso acima de 0,3 mm.
- Presets e ferramentas salvos antes da mudança perdiam o Z; agora a largura equivalente é
  deduzida do Z antigo (erro < 1 µm).

## [0.2.0] — 2026-10-15

### Adicionado
- **Assistente de configuração da máquina:** passo a passo com teste ao vivo dos fins de curso
  (polaridade, fios trocados, ruído), direção dos eixos e homing, com cópia de segurança do `$$`
  e relatório final.
- Simulador com modelo físico das chaves (NA/NF, polaridade do GRBL AVR × Grbl_Esp32, `$5`),
  homing real com recuo `$27` e alarmes 1, 8 e 9.

### Alterado
- Interface reorganizada (faixa de comandos, árvore do projeto por categorias, inspetor de
  propriedades) com tema inspirado no GitHub — escuro, claro e alto contraste.

### Corrigido
- Homing bloqueado para sempre quando uma única chave estava encostada; agora só bloqueia quando
  todas as chaves leem acionadas em repouso (assinatura de polaridade invertida).
- Leitura do campo `Pn` do Grbl_Esp32, que some do status quando nenhum pino está ativo.
- Botão *Parar* também disponível durante jog, homing, sonda e macros.

## [0.1.0] — 2026-10

### Adicionado
- Leitura de Gerber RS-274X/X2 e Excellon, com detecção automática do papel de cada arquivo.
- Operações de CAM: isolamento, limpeza de cobre (NCC), recorte com pontes, furação e
  painelização, com otimização de percurso.
- Pós-processador GRBL 1.1 (fresadora, laser `$32=1`, sem troca de ferramenta) e preview com
  estimativa de tempo.
- Controle da máquina por USB ou WiFi (Telnet): streaming por contagem de caracteres, jog,
  overrides, sonda Z, heightmap (autolevel), macros e explicação de erros e alarmes.
- Biblioteca de ferramentas, presets, edição manual de caminhos, posicionamento e dupla face.

[Não lançado]: https://github.com/joao-goncalves-eng/BrokCAM/compare/v0.5.1...HEAD
[0.5.1]: https://github.com/joao-goncalves-eng/BrokCAM/compare/v0.5.0...v0.5.1
[0.5.0]: https://github.com/joao-goncalves-eng/BrokCAM/compare/v0.5.0-beta.1...v0.5.0
[0.5.0-beta.1]: https://github.com/joao-goncalves-eng/BrokCAM/compare/v0.4.1...v0.5.0-beta.1
[0.4.1]: https://github.com/joao-goncalves-eng/BrokCAM/compare/v0.4.0...v0.4.1
[0.4.0]: https://github.com/joao-goncalves-eng/BrokCAM/compare/v0.3.0...v0.4.0
[0.3.0]: https://github.com/joao-goncalves-eng/BrokCAM/releases/tag/v0.3.0
