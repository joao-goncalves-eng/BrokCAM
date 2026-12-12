# Versionamento do BrokCAM

## Esquema: `MAIOR.MENOR.CORREÇÃO` (SemVer)

| Muda o número… | Quando | Exemplo |
|---|---|---|
| **CORREÇÃO** `0.3.0 → 0.3.1` | só correções de bug, nada novo para o usuário | Z da V-bit errado em polegadas |
| **MENOR** `0.3.1 → 0.4.0` | recurso novo, projetos `.bcam` antigos continuam abrindo | importar DXF/SVG |
| **MAIOR** `0.x → 1.0.0` | quebra compatibilidade (projeto, presets, biblioteca) ou marco de estabilidade | primeira versão validada em hardware real |

Enquanto estiver em `0.x`, o software é considerado em desenvolvimento. A **1.0.0** fica reservada
para quando o fluxo completo for validado cortando placas reais na máquina.

### Versões de teste (beta / alpha / rc)

Para testar recursos novos antes de lançar, use um sufixo SemVer: `0.5.0-beta.1`, `0.5.0-beta.2`,
… e depois `0.5.0`. A tag `v0.5.0-beta.1` gera os mesmos pacotes, mas a release é publicada como
**pré-release** (não vira a "Latest" do GitHub). O instalador do Windows usa só a parte numérica
(`0.5.0`) nos metadados do `.exe`, porque o Windows não aceita letras ali.

## Onde a versão mora

Fonte única: `brokcam/__init__.py` → `__version__ = "X.Y.Z"`.
Ela aparece em *Ajuda → Sobre* e nos metadados do aplicativo. Não escreva o número em outro lugar.

## Ramos

- `main` — sempre estável: a suíte de testes passa e o app abre.
- `feat/<nome>` — recurso novo (ex.: `feat/importar-dxf`).
- `fix/<nome>` — correção (ex.: `fix/z-vbit-polegadas`).

Trabalhe no ramo, rode os testes e junte em `main` (merge ou Pull Request no GitHub).

## Mensagens de commit (Conventional Commits)

```
feat: gera um G-code por diâmetro de furo
fix: limita o Z da fresa em V a -10 mm
docs: atualiza capturas de tela do README
test: cobre homing com chave encostada
refactor: separa o parser de aberturas do Gerber
chore: atualiza dependências
```

`feat` costuma virar versão MENOR; `fix`, CORREÇÃO; `BREAKING CHANGE:` no corpo, MAIOR.

## Como lançar uma versão

Os pacotes (instalador e portátil para Windows, `.tar.gz` para Linux) são gerados, testados e
publicados pelo **GitHub Actions** (`.github/workflows/release.yml`) quando uma tag `vX.Y.Z` chega
ao GitHub. Ninguém precisa anexar arquivos à mão.

```powershell
# 1. Testes
$env:QT_QPA_PLATFORM="offscreen"
.venv\Scripts\python.exe -m pytest -q --ignore=tests/test_ui_screenshots.py

# 2. Atualize brokcam/__init__.py e mova os itens de "Não lançado" no CHANGELOG.md
#    para uma seção nova "## [X.Y.Z] — AAAA-MM-DD" (e atualize os links no fim do arquivo).
#    Confira se versão e CHANGELOG batem (o workflow faz a mesma conferência):
.venv\Scripts\python.exe tools\notas_release.py --check X.Y.Z

# 3. Commit e tag anotada
git add -A
git commit -m "release: vX.Y.Z"
git tag -a vX.Y.Z -m "BrokCAM vX.Y.Z"

# 4. Envie o commit e a tag — isso dispara o workflow de release
git push origin main
git push origin vX.Y.Z
```

Acompanhe em **Actions → Release** (~15 min). O workflow:

1. confere se a tag bate com `brokcam/__init__.py` e se o CHANGELOG tem a seção da versão;
2. roda a suíte de testes no Linux, sem tela;
3. gera o executável no Windows e no Linux com o `BrokCAM.spec` e testa cada um com `--smoke-test`;
4. monta o instalador com o Inno Setup (`installer/BrokCAM.iss`) e testa instalar → abrir →
   desinstalar em silêncio;
5. publica a release `vX.Y.Z` com os pacotes, um `SHA256SUMS.txt` e as notas geradas do
   CHANGELOG (`tools/notas_release.py`).

Se alguma etapa falhar, nada é publicado: corrija, apague a tag (`git tag -d vX.Y.Z` e
`git push origin :refs/tags/vX.Y.Z`) e repita os passos 3–4. Rodar o workflow de novo numa tag
que já tem release só substitui os arquivos e as notas.

**Testar os pacotes antes de lançar:** em *Actions → Release → Run workflow* (escolha o ramo) o
workflow faz tudo, menos publicar; os pacotes ficam em *Artifacts* na página da execução.

**Gerar localmente** (sem GitHub): `GerarExecutavel.bat` cria `dist\BrokCAM\`, o `.zip` e, se o
[Inno Setup 6](https://jrsoftware.org/isdl.php) estiver instalado, o instalador. A pasta `dist\`
não vai para o Git.
