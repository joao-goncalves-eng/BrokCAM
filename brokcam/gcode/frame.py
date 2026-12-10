"""Contorno da área de trabalho ("Frame", como no RDWorks/LightBurn).

Antes de usinar, a máquina percorre o retângulo envolvente do trabalho com a ferramenta
ACIMA da placa (Z seguro) e o spindle desligado, para o operador conferir se a placa de
cobre está no lugar certo, se cabe inteira e se a ferramenta não passa sobre um grampo.

O retângulo não é uma macro fixa: é calculado na hora a partir do programa carregado
(só os movimentos de corte, ``G1/G2/G3``) ou do contorno da placa do projeto, então já
considera dupla face, autolevel, recorte etc.

Módulo puro (sem Qt). O programa gerado é G-code GRBL comum e vai pelo mesmo envio dos
programas (``stream_program``): na DLC32 é enviado como está; na Roland MDX-40A o
controlador converte para NC Code como faz com qualquer programa. Por isso Pausar, Parar e
o progresso funcionam igual durante o contorno.

Diferença entre as máquinas: na MDX-40A um ``G1`` com o spindle desligado para a máquina
com erro. Sem spindle, o contorno da MDX usa ``G0`` (velocidade de deslocamento da própria
máquina) e a pausa nos cantos é o que dá tempo de olhar; com o spindle ligado usa ``G1``
no avanço escolhido.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable

from brokcam.core.params import ParamGroup, ParamSpec

__all__ = ["FRAME_GROUP", "FrameResult", "cut_bounds", "frame_corners", "frame_program", "frame_summary"]

Bounds = tuple[float, float, float, float]          # xmin, ymin, xmax, ymax (mm, trabalho)


FRAME_GROUP = ParamGroup(
    key="frame", title="Contorno da área (Frame)",
    description=("A máquina percorre o retângulo que envolve o trabalho com a ferramenta acima da placa e "
                 "o spindle desligado, para você conferir a posição da placa de cobre antes de usinar. "
                 "Use depois de definir o zero de trabalho (X0 Y0)."),
    params=(
        ParamSpec("source", "Área", "choice", "program",
                  "De onde vem o retângulo. “Programa carregado” usa só os movimentos de corte do G-code que "
                  "está no painel Programa (exatamente a área que a fresa vai percorrer). “Contorno da placa” "
                  "usa o Edge_Cuts/contorno do projeto aberto.",
                  choices=(("program", "Programa carregado"), ("board", "Contorno da placa"))),
        ParamSpec("margin", "Margem", "float", 0.0,
                  "Folga acrescentada em volta do retângulo, nos quatro lados. O G-code guarda o CENTRO da "
                  "fresa: no recorte, a borda externa do corte fica um raio além. Use o raio da fresa de "
                  "recorte (ex.: 0,5 mm para fresa de 1 mm) para ver a área real, ou mais para conferir a "
                  "distância até os grampos.", unit="mm", minimum=0.0, maximum=50.0, step=0.5, decimals=2),
        ParamSpec("z_safe", "Altura (Z seguro)", "float", 3.0,
                  "Altura da ponta da ferramenta acima do zero Z durante o contorno. Baixo o bastante para "
                  "ver onde ela aponta, alto o bastante para passar sobre grampos e fita. Típico: 2–5 mm.",
                  unit="mm", minimum=0.5, maximum=50.0, step=0.5, decimals=2),
        ParamSpec("feed", "Velocidade", "float", 1000.0,
                  "Velocidade ao percorrer os lados (G1). Devagar o suficiente para acompanhar com os olhos: "
                  "800–1500 mm/min. Na MDX-40A sem spindle o contorno usa a velocidade de deslocamento (G0) "
                  "da própria máquina e este valor não se aplica.",
                  unit="mm/min", minimum=50.0, maximum=10000.0, step=100.0, decimals=0),
        ParamSpec("corner_dwell", "Pausa em cada canto", "float", 0.5,
                  "Tempo parado em cada canto (G4), para conferir se a ponta está sobre o cobre e longe dos "
                  "grampos. 0 = sem pausa. Na MDX-40A sem spindle é o que dá tempo de olhar.",
                  unit="s", minimum=0.0, maximum=10.0, step=0.5, decimals=1),
        ParamSpec("loops", "Voltas", "int", 1,
                  "Quantas vezes percorrer o retângulo.", minimum=1, maximum=10, decimals=0),
        ParamSpec("spindle", "Ligar o spindle", "bool", False,
                  "Normalmente o contorno é feito com o spindle DESLIGADO (mais seguro e silencioso). Ligue "
                  "só se quiser o contorno da MDX-40A em velocidade controlada (G1 exige spindle ligado "
                  "nela). A ferramenta continua no Z seguro, sem tocar a placa."),
        ParamSpec("spindle_rpm", "Rotação", "float", 8000.0,
                  "Rotação do spindle durante o contorno (só com “Ligar o spindle”). A MDX-40A aceita "
                  "4500–15000 RPM.", unit="RPM", minimum=0.0, maximum=60000.0, step=500.0, decimals=0,
                  visible_if=(("spindle", (True,)),)),
    ),
)


@dataclass(frozen=True)
class FrameResult:
    """Programa do contorno e o retângulo efetivamente percorrido (com a margem)."""
    lines: list[str]
    rect: Bounds

    @property
    def width(self) -> float:
        return self.rect[2] - self.rect[0]

    @property
    def height(self) -> float:
        return self.rect[3] - self.rect[1]


def cut_bounds(lines: Iterable[str] | str) -> Bounds | None:
    """Retângulo (xmin, ymin, xmax, ymax) dos movimentos de CORTE do programa, em mm.

    Ignora os deslocamentos rápidos (G0) — senão a ida até o primeiro ponto ou a volta para
    X0 Y0 no fim aumentariam o retângulo. Usa o mesmo interpretador do preview (G90/G91,
    G20/G21, arcos). ``None`` se o programa não corta nada.
    """
    from brokcam.gcode.preview import parse_gcode
    text = lines if isinstance(lines, str) else "\n".join(lines)
    if not text.strip():
        return None
    pv = parse_gcode(text)
    if not len(pv.feeds):
        return None
    f = pv.feeds.reshape(-1, 3)
    return (float(f[:, 0].min()), float(f[:, 1].min()), float(f[:, 0].max()), float(f[:, 1].max()))


def frame_corners(bounds: Bounds, margin: float = 0.0) -> list[tuple[float, float]]:
    """Os 4 cantos do retângulo (com margem), no sentido anti-horário a partir do inferior esquerdo."""
    x0, y0, x1, y1 = bounds
    if x1 < x0 or y1 < y0:
        raise ValueError("Retângulo inválido (mínimo maior que o máximo).")
    m = max(0.0, float(margin))
    x0, y0, x1, y1 = x0 - m, y0 - m, x1 + m, y1 + m
    return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]


def _n(v: float, dec: int = 3) -> str:
    s = f"{v:.{dec}f}"
    if "." in s:                       # só zeros decimais: "1000" continua "1000"
        s = s.rstrip("0").rstrip(".")
    return "0" if s in ("", "-0") else s


def frame_program(bounds: Bounds, settings: dict | None = None, machine: str = "grbl") -> FrameResult:
    """Gera o G-code do contorno para ``bounds`` (mm, coordenadas de trabalho).

    ``settings``: valores do :data:`FRAME_GROUP` (os que faltarem usam o padrão).
    ``machine``: ``"grbl"`` (DLC32/Arduino/Grbl_Esp32) ou ``"mdx"`` (Roland MDX-40A). O texto
    é sempre G-code GRBL; ``"mdx"`` só troca o G1 por G0 quando o spindle está desligado.
    """
    s = FRAME_GROUP.validate(dict(settings or {}))
    corners = frame_corners(bounds, s["margin"])
    x0, y0 = corners[0]
    x1, y1 = corners[2]
    if x1 - x0 < 1e-6 and y1 - y0 < 1e-6:
        raise ValueError("A área tem tamanho zero: não há o que contornar.")
    spindle = bool(s["spindle"])
    rapid_sides = machine == "mdx" and not spindle
    z = float(s["z_safe"])
    dwell = float(s["corner_dwell"])
    w, h = x1 - x0, y1 - y0
    out = [f"(BrokCAM - contorno da area / frame: {w:.2f} x {h:.2f} mm)",
           f"(Retangulo X{_n(x0)}..{_n(x1)} Y{_n(y0)}..{_n(y1)}, Z seguro {_n(z, 2)} mm)",
           "G21 G90",
           f"G0 Z{_n(z)}"]
    if spindle:
        out += [f"M3 S{int(round(s['spindle_rpm']))}", "G4 P2"]
    else:
        out.append("M5")
    out.append(f"G0 X{_n(x0)} Y{_n(y0)}")
    pause = [f"G4 P{_n(dwell, 2)}"] if dwell > 0 else []
    out += pause
    feed_word = f" F{_n(s['feed'], 0)}"
    for _ in range(int(s["loops"])):
        for x, y in corners[1:] + corners[:1]:
            if rapid_sides:
                out.append(f"G0 X{_n(x)} Y{_n(y)}")
            else:
                out.append(f"G1 X{_n(x)} Y{_n(y)}{feed_word}")
                feed_word = ""
            out += pause
    if spindle:
        out.append("M5")
    out.append("M2")
    return FrameResult(out, (x0, y0, x1, y1))


def frame_summary(res: FrameResult) -> str:
    """Texto curto para a interface: “30,00 × 20,00 mm (X 0,00…30,00 · Y 0,00…20,00)”."""
    x0, y0, x1, y1 = res.rect

    def f(v: float) -> str:
        return f"{v:.2f}".replace(".", ",")
    return f"{f(res.width)} × {f(res.height)} mm (X {f(x0)}…{f(x1)} · Y {f(y0)}…{f(y1)})"
