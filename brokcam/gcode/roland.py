"""Conversão de G-code GRBL para o "NC Code" da Roland MDX-40A.

O BrokCAM continua gerando G-code GRBL (um único pós-processador, já testado); este módulo
traduz o programa para o dialeto que o interpretador NC da MDX-40A aceita, no momento do
envio (``brokcam.machine.mdx``) ou ao salvar um arquivo ``.nc`` para a Roland.

Regras do interpretador (manual "NC Code Reference Manual" da Roland, seção 2-7, e notas
do projeto RollingMill, testadas numa MDX-40A real):

* o programa precisa começar com ``%`` e terminar com ``M02`` ou ``M30`` num bloco sozinho —
  sem o fim de programa a máquina para e acende a luz VIEW;
* códigos G e M com **dois dígitos** (``G01``, ``M03``); códigos com ponto (``G38.2``) não
  existem; ``G93``/``G94``, ``M04`` (anti-horário), ``M07``/``M08``/``M09`` não existem;
* coordenadas e avanço **sempre com ponto decimal** (sem ponto, conforme o ajuste da máquina,
  ``X10`` pode valer 0,010 mm) e no máximo 3 casas;
* ``S`` é inteiro em RPM (a MDX-40A trabalha de 4500 a 15000 RPM) e não liga o spindle:
  é preciso ``M03`` antes de qualquer corte (senão a máquina para com erro);
* ``G04`` com ``P`` em **milissegundos inteiros** (no GRBL, ``P`` é em segundos);
* comentários só em linha própria e sem parênteses dentro — aqui eles são simplesmente
  removidos;
* ``G53`` só em ``G90``.

Pausas programadas (``M0``/``M1``, usadas pelo BrokCAM na troca de ferramenta) não são
mandadas à máquina: na MDX o ``M00`` só é liberado no painel da própria máquina. Em vez
disso o programa é dividido em **segmentos**, cada um um programa NC completo; o BrokCAM
envia um, espera a máquina parar, mostra a pausa e só envia o próximo quando o usuário
clica em *Retomar* (como a opção "pausar entre arquivos" do VPanel). Cada segmento repete o
estado modal (unidades, G90/G91, plano, sistema de coordenadas, avanço e spindle).

Módulo puro (sem Qt, sem USB).
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Iterable

__all__ = [
    "NcLine", "NcSegment", "RolandProgram", "convert", "to_roland_text",
    "SUPPORTED_G", "SUPPORTED_M", "RPM_MIN", "RPM_MAX", "WCS_CODE",
]

#: Códigos G e M da lista de palavras do manual NC da Roland (seção 2-7).
SUPPORTED_G = frozenset({
    0, 1, 2, 3, 4, 10, 17, 18, 19, 20, 21, 28, 39, 40, 41, 42, 43, 49, 50, 51,
    53, 54, 55, 56, 57, 58, 59, 80, 81, 82, 83, 85, 86, 89, 90, 91, 92, 98, 99,
})
SUPPORTED_M = frozenset({0, 1, 2, 3, 5, 6, 12, 13, 14, 15, 16, 17, 30})

#: Faixa de rotação do spindle da MDX-40A (RPM).
RPM_MIN = 4500
RPM_MAX = 15000

#: Sistema de coordenadas de trabalho usado pelo BrokCAM na MDX (o "zero" do BrokCAM).
WCS_CODE = "G54"

_COMMENT = re.compile(r"\([^)]*\)?|;.*$")
_WORD = re.compile(r"([A-Za-z])\s*([-+]?(?:\d+\.?\d*|\.\d+))")
_AXES = "XYZAIJKR"

# códigos GRBL que não existem na MDX mas podem ser descartados sem mudar o resultado
_DROP_G = {94: "G94 (avanço por minuto já é o padrão da MDX)",
           61: "G61 (modo de caminho não existe na MDX)",
           64: "G64 (modo de caminho não existe na MDX)"}
_DROP_M = {6: "M6 (troca manual: a pausa do programa cuida disso)",
           7: "M7 (a MDX não tem refrigeração controlada pelo programa)",
           8: "M8 (a MDX não tem refrigeração controlada pelo programa)",
           9: "M9 (a MDX não tem refrigeração controlada pelo programa)"}
_ERR_G = {
    93: "G93 (avanço por inverso do tempo) não existe na MDX-40A.",
    28: "G28/G30 funcionam de outro jeito na MDX-40A (retorno ao ponto de referência); "
        "use um movimento G0 explícito.",
    30: "G28/G30 funcionam de outro jeito na MDX-40A (retorno ao ponto de referência); "
        "use um movimento G0 explícito.",
    10: "G10 (gravar origens pelo programa) tem outro significado na MDX-40A; defina o zero "
        "pelo painel da máquina.",
    92: "G92 tem outro significado na MDX-40A; defina o zero pelo painel da máquina.",
}


@dataclass
class NcLine:
    """Uma linha do programa NC e a linha (1-based) do G-code original que a gerou.

    ``synthetic``: linha criada pela conversão (cabeçalho, fim, religar spindle).
    """
    src: int
    text: str
    synthetic: bool = False


@dataclass
class NcSegment:
    """Um programa NC completo (``%`` … ``M02``) enviado de uma vez à máquina.

    ``pause_before``: texto da pausa mostrada ao usuário ANTES deste segmento (vazio no
    primeiro). ``pause_line``: linha original do ``M0`` que gerou a pausa.
    """
    lines: list[NcLine] = field(default_factory=list)
    pause_before: str = ""
    pause_line: int = 0

    def text(self) -> str:
        return "".join(ln.text + "\n" for ln in self.lines)

    @property
    def has_content(self) -> bool:
        return any(not ln.synthetic for ln in self.lines)


@dataclass
class RolandProgram:
    segments: list[NcSegment] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    total_src: int = 0

    @property
    def ok(self) -> bool:
        return not self.errors

    @property
    def n_blocks(self) -> int:
        return sum(len(s.lines) for s in self.segments)


def _num(v: float, decimals: int = 3) -> str:
    """Número sempre com ponto decimal e no máximo ``decimals`` casas (``10`` → ``10.0``)."""
    s = f"{v:.{decimals}f}".rstrip("0")
    if s.endswith("."):
        s += "0"
    if s in ("-0.0", "+0.0"):
        s = "0.0"
    return s


@dataclass
class _Modal:
    units: str = "G21"
    distance: str = "G90"
    plane: str = "G17"
    wcs: str = WCS_CODE
    motion: str = "G00"
    feed: float | None = None
    spindle_on: bool = False
    rpm: int | None = None

    def header(self) -> str:
        return f"{self.units} {self.distance} {self.plane} {self.wcs}"


def _words(line: str, lineno: int, errors: list[str]) -> list[tuple[str, float, str]] | None:
    """``[(letra, valor, texto original do número)]``; ``None`` se houver texto inválido."""
    out: list[tuple[str, float, str]] = []
    pos = 0
    s = line.strip()
    for m in _WORD.finditer(s):
        gap = s[pos:m.start()].strip()
        if gap:
            errors.append(f"Linha {lineno}: texto não reconhecido “{gap}”.")
            return None
        out.append((m.group(1).upper(), float(m.group(2)), m.group(2)))
        pos = m.end()
    if s[pos:].strip():
        errors.append(f"Linha {lineno}: texto não reconhecido “{s[pos:].strip()}”.")
        return None
    return out


def convert(lines: Iterable[str] | str, *, split_pauses: bool = True,
            rpm_min: int = RPM_MIN, rpm_max: int = RPM_MAX,
            warmup_ms: int = 2000) -> RolandProgram:
    """Traduz um programa G-code GRBL para NC Code da MDX-40A.

    ``split_pauses``: divide o programa em segmentos nas pausas ``M0``/``M1`` (envio pelo
    BrokCAM); com ``False`` as pausas viram ``M00`` (arquivo para outro programa — a pausa é
    liberada no painel da máquina). ``warmup_ms``: espera (G04) depois de religar o spindle
    no início de um segmento que continua com o spindle ligado.

    Nunca levanta exceção por causa do conteúdo: problemas vão para ``errors`` (impedem o
    envio) ou ``warnings`` (informativos), sempre com o número da linha original.
    """
    if isinstance(lines, str):
        lines = lines.splitlines()
    src = list(lines)
    prog = RolandProgram(total_src=len(src))
    warn_once: set[str] = set()

    def warn(key: str, text: str) -> None:
        if key not in warn_once:
            warn_once.add(key)
            prog.warnings.append(text)

    st = _Modal()
    seg = NcSegment(lines=[NcLine(0, "%", True), NcLine(0, st.header(), True)])
    prog.segments.append(seg)
    need_feed = False            # 1º corte de um segmento novo precisa repetir o F
    ended = False

    def new_segment(pause_line: int, message: str) -> None:
        nonlocal seg, need_feed
        restore = st.spindle_on
        seg.lines += [NcLine(pause_line, "M05", True), NcLine(pause_line, "M02", True)]
        seg = NcSegment(pause_before=message, pause_line=pause_line,
                        lines=[NcLine(pause_line, "%", True), NcLine(pause_line, st.header(), True)])
        if restore:
            seg.lines.append(NcLine(pause_line, f"S{st.rpm or rpm_min} M03", True))
            if warmup_ms > 0:
                seg.lines.append(NcLine(pause_line, f"G04 P{int(warmup_ms)}", True))
        prog.segments.append(seg)
        need_feed = st.feed is not None

    for lineno, raw in enumerate(src, start=1):
        text = _COMMENT.sub("", raw).strip()
        if not text or text == "%":
            continue
        if ended:
            warn("after_end", f"Linha {lineno}: há comandos depois do fim do programa (M2/M30); "
                              "eles foram ignorados.")
            continue
        if text.startswith("$"):
            prog.errors.append(f"Linha {lineno}: “{text}” é um comando do GRBL ($) e não existe "
                               "na MDX-40A. Remova-o do programa.")
            continue
        words = _words(text, lineno, prog.errors)
        if words is None:
            continue
        gs: list[str] = []
        axes: dict[str, float] = {}
        others: dict[str, float] = {}
        ms: list[int] = []
        line_ok = True
        for letter, val, txt in words:
            if letter == "N":
                continue
            if letter == "G":
                if "." in txt and abs(val - round(val)) > 1e-9:
                    prog.errors.append(f"Linha {lineno}: G{txt} não existe na MDX-40A (códigos G com "
                                       "ponto, como G38.2, não são aceitos; a sonda da MDX é o "
                                       "sensor Z0 do painel).")
                    line_ok = False
                    continue
                g = int(round(val))
                if g in _DROP_G:
                    warn(f"g{g}", f"Removido {_DROP_G[g]}.")
                elif g in _ERR_G:
                    prog.errors.append(f"Linha {lineno}: {_ERR_G[g]}")
                    line_ok = False
                elif g not in SUPPORTED_G:
                    prog.errors.append(f"Linha {lineno}: G{g} não é aceito pela MDX-40A.")
                    line_ok = False
                else:
                    gs.append(f"G{g:02d}")
            elif letter == "M":
                m = int(round(val))
                if m in _DROP_M:
                    warn(f"m{m}", f"Removido {_DROP_M[m]}.")
                elif m == 4:
                    prog.errors.append(f"Linha {lineno}: M4 (spindle anti-horário) não existe na "
                                       "MDX-40A; use M3.")
                    line_ok = False
                elif m not in SUPPORTED_M:
                    prog.errors.append(f"Linha {lineno}: M{m} não é aceito pela MDX-40A.")
                    line_ok = False
                else:
                    ms.append(m)
            elif letter == "T":
                warn("tool", "Removidas as palavras T (a MDX-40A não tem troca automática de "
                             "ferramenta; a troca é feita na pausa do programa).")
            elif letter in _AXES:
                axes[letter] = val
            elif letter in ("F", "S", "P"):
                others[letter] = val
            else:
                prog.errors.append(f"Linha {lineno}: a palavra {letter} não é aceita pela MDX-40A.")
                line_ok = False
        if not line_ok:
            continue

        # ---- estado modal
        for code in gs:
            if code in ("G20", "G21"):
                st.units = code
            elif code in ("G90", "G91"):
                st.distance = code
            elif code in ("G17", "G18", "G19"):
                st.plane = code
            elif code in ("G54", "G55", "G56", "G57", "G58", "G59"):
                st.wcs = code
            elif code in ("G00", "G01", "G02", "G03"):
                st.motion = code
        if "G53" in gs and st.distance != "G90":
            prog.errors.append(f"Linha {lineno}: G53 (coordenadas de máquina) só é aceito em G90 "
                               "(absoluto) na MDX-40A.")
            continue
        dwell = "G04" in gs
        if "P" in others and not dwell:
            prog.errors.append(f"Linha {lineno}: a palavra P só é aceita aqui na pausa G4.")
            continue

        pause = [m for m in ms if m in (0, 1)]
        end = [m for m in ms if m in (2, 30)]
        ms = [m for m in ms if m not in (0, 1, 2, 30)]

        out: list[str] = list(gs)
        motion = next((c for c in gs if c in ("G00", "G01", "G02", "G03")), None)
        if axes and not dwell and motion is None and "G53" not in gs:
            motion = st.motion
            out.insert(0, motion)            # movimento sem G explícito: usa o modal
        for a in _AXES:
            if a in axes:
                out.append(a + _num(axes[a]))
        if dwell:
            out.append(f"P{max(0, int(round(others.get('P', 0.0) * 1000)))}")
        cutting = bool(axes) and motion in ("G01", "G02", "G03")
        if "F" in others:
            st.feed = float(others["F"])
            out.append("F" + _num(st.feed, 1))
            need_feed = False
        elif need_feed and cutting:
            out.append("F" + _num(st.feed or 0.0, 1))
            need_feed = False
        if "S" in others:
            rpm = int(round(others["S"]))
            if rpm < rpm_min or rpm > rpm_max:
                clamped = min(max(rpm, rpm_min), rpm_max)
                warn(f"rpm{rpm}", f"Linha {lineno}: S{rpm} está fora da faixa da MDX-40A "
                                  f"({rpm_min}–{rpm_max} RPM); usado S{clamped}.")
                rpm = clamped
            st.rpm = rpm
            out.append(f"S{rpm}")
        for m in ms:
            out.append(f"M{m:02d}")
            if m == 3:
                st.spindle_on = True
            elif m == 5:
                st.spindle_on = False

        if cutting and not st.spindle_on:
            prog.errors.append(f"Linha {lineno}: corte (G1/G2/G3) com o spindle desligado. Na MDX-40A "
                               "isso para a máquina com erro; ligue o spindle (M3 S…) antes.")
            continue

        if out:
            seg.lines.append(NcLine(lineno, " ".join(out)))
        if pause:
            if split_pauses:
                new_segment(lineno, _pause_message(src, lineno))
            else:
                seg.lines.append(NcLine(lineno, "M00"))
        if end:
            seg.lines.append(NcLine(lineno, f"M{end[0]:02d}", True))
            ended = True

    if not ended:
        last = len(src)
        seg.lines += [NcLine(last, "M05", True), NcLine(last, "M02", True)]
        if seg.has_content or len(prog.segments) == 1:
            warn("no_end", "O programa não terminava com M2/M30; foi acrescentado M02 (sem ele a "
                           "MDX-40A para e acende a luz VIEW).")
    # pausa logo antes do fim: o último segmento não tem nada a fazer
    if len(prog.segments) > 1 and not prog.segments[-1].has_content:
        prog.segments.pop()
    return prog


_MSG = re.compile(r"\(\s*MSG\s*,([^)]*)\)", re.IGNORECASE)


def _pause_message(src: list[str], lineno: int) -> str:
    """Texto da pausa: o ``(MSG,...)`` mais próximo antes do M0, ou um texto padrão."""
    for i in range(lineno - 1, max(0, lineno - 6) - 1, -1):
        m = _MSG.search(src[i])
        if m:
            return m.group(1).strip()
    return "Pausa programada (M0). Faça a troca de ferramenta ou o ajuste necessário e clique em Retomar."


def to_roland_text(lines: Iterable[str] | str) -> tuple[str, RolandProgram]:
    """Programa NC num único arquivo (para salvar). Pausas viram ``M00``.

    Levanta ``ValueError`` (com a lista de problemas) se o programa não puder ser convertido.
    """
    prog = convert(lines, split_pauses=False)
    if not prog.ok:
        raise ValueError("\n".join(prog.errors))
    return prog.segments[0].text(), prog
