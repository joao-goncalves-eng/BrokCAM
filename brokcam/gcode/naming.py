"""Nomes padronizados dos caminhos e dos arquivos de G-code (numeração na ordem de usinagem).

Cada caminho do projeto recebe um número de dois dígitos na ordem em que a placa é feita e um
nome montado a partir de um padrão configurável, por exemplo::

    00_teste-borda                (contorno da área, opcional ao salvar todos)
    01_isolamento_fresa0,1mm
    02_limpeza_fresa0,8mm
    03_furo_broca0,9mm            (furos do menor para o maior)
    04_furo_broca1,2mm
    05_recorte_fresa1mm           (sempre por último)

O mesmo nome aparece na árvore do projeto e vira o nome do arquivo ao salvar (com a vírgula
decimal trocada por ``-``: ``01_isolamento_fresa0-1mm.nc``).

Módulo puro (sem Qt): :func:`plan_names` recebe os jobs e devolve número e nome de cada um.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Sequence

from brokcam.core.model import Job
from brokcam.core.params import ParamGroup, ParamSpec, register, set_conditions

__all__ = ["NAMING_GROUP", "NamedJob", "plan_names", "frame_name", "tool_label", "render_name",
           "DEFAULT_PATTERN"]

DEFAULT_PATTERN = "{n}_{op}_{ferramenta}"

NAMING_GROUP = register(ParamGroup(
    key="naming",
    title="Nomes dos caminhos e G-codes",
    description=(
        "Dá a cada caminho do projeto um número de 00 a 99 na ordem em que a placa é feita "
        "(teste de borda, isolamento, limpeza, furos do menor para o maior e, por último, o "
        "recorte) e um nome montado pelo padrão abaixo. O nome aparece na árvore do projeto e é "
        "usado como nome do arquivo ao salvar o G-code, para você mandar os arquivos à máquina "
        "na ordem certa sem pensar."),
    params=(
        ParamSpec("enabled", "Numerar e nomear automaticamente", "bool", True,
                  "Ligado: os caminhos são renumerados sempre que um caminho é gerado ou removido, e os "
                  "arquivos salvos usam o padrão abaixo. Desligado: volta aos nomes descritivos antigos "
                  "(ex.: 'Gerber_BottomLayer.GBL - isolamento'). Não altera o G-code, só os nomes."),
        ParamSpec("pattern", "Padrão do nome", "str", DEFAULT_PATTERN,
                  "Como o nome é montado. Campos disponíveis: {n} = número na ordem de usinagem (00, 01…); "
                  "{op} = operação (isolamento, limpeza, furo, recorte); {ferramenta} = ferramenta usada "
                  "(ex.: broca0,9mm, fresa0,1mm, vbit30-0,1mm); {diametro} = só o diâmetro (ex.: 0,9mm); "
                  "{camada} = nome do arquivo de origem; {projeto} = nome do projeto .bcam. Exemplo: "
                  "'{n}_{op}_{ferramenta}' gera '03_furo_broca0,9mm'. Separadores sobrando (campo vazio) "
                  "são removidos sozinhos."),
        ParamSpec("drill_first", "Furar antes de isolar", "bool", False,
                  "Desligado (padrão): isolamento e limpeza primeiro, depois os furos do menor para o maior "
                  "e o recorte por último — a fresa fina trabalha com a placa ainda inteira e lisa. "
                  "Ligado: os furos vêm logo depois do teste de borda, antes do isolamento (há quem prefira "
                  "para usar os furos como referência visual). O recorte continua sempre por último."),
        ParamSpec("frame_file", "Salvar o teste de borda como 00", "bool", True,
                  "Ao salvar todos os G-codes do projeto de uma vez, grava também o arquivo 00 com o "
                  "contorno da área (a ferramenta passa ACIMA da placa, com o spindle desligado, em volta "
                  "de tudo que vai ser cortado). Serve para conferir a posição da placa e dos grampos antes "
                  "de começar, inclusive em outro programa de envio (Candle, cartão SD). Os caminhos "
                  "começam sempre em 01, com ou sem este arquivo."),
        ParamSpec("op_frame", "Nome: teste de borda", "str", "teste-borda",
                  "Palavra usada em {op} para o arquivo 00 do contorno da área."),
        ParamSpec("op_isolation", "Nome: isolamento", "str", "isolamento",
                  "Palavra usada em {op} para o isolamento de trilhas."),
        ParamSpec("op_ncc", "Nome: limpeza", "str", "limpeza",
                  "Palavra usada em {op} para a limpeza de cobre."),
        ParamSpec("op_drilling", "Nome: furo", "str", "furo",
                  "Palavra usada em {op} para a furação (um arquivo por broca)."),
        ParamSpec("op_cutout", "Nome: recorte", "str", "recorte",
                  "Palavra usada em {op} para o recorte da placa."),
        ParamSpec("op_other", "Nome: outros", "str", "caminho",
                  "Palavra usada em {op} para caminhos de outras origens (G-code importado, por exemplo)."),
    ),
))
set_conditions(NAMING_GROUP, {k: (("enabled", (True,)),) for k in
                              ("pattern", "drill_first", "frame_file", "op_frame", "op_isolation", "op_ncc",
                               "op_drilling", "op_cutout", "op_other")})

# ordem padrão de usinagem (menor = antes); o teste de borda é sempre 00
_RANK = {"isolation": 10, "ncc": 20, "drilling": 30, "cutout": 90}
_OP_KEY = {"isolation": "op_isolation", "ncc": "op_ncc", "drilling": "op_drilling", "cutout": "op_cutout"}


@dataclass(frozen=True)
class NamedJob:
    job_id: int
    number: int
    name: str


def _mm(v: float) -> str:
    """0.9 -> '0,9mm'; 1.0 -> '1mm' (vírgula decimal, sem zeros à direita)."""
    return f"{round(float(v), 4):g}".replace(".", ",") + "mm"


def _tools(job: Job) -> list[Any]:
    out: list[Any] = []
    seen: set[tuple[Any, ...]] = set()
    for op in job.ops:
        t = op.tool
        key = (getattr(t, "shape", ""), round(float(t.diameter), 4), round(float(getattr(t, "vbit_angle", 0)), 2),
               round(float(getattr(t, "vbit_tip", 0)), 4))
        if key not in seen:
            seen.add(key)
            out.append(t)
    return out


def _one_tool(t: Any) -> str:
    shape = getattr(t, "shape", "flat")
    if shape == "drill":
        return "broca" + _mm(t.diameter)
    if shape == "vbit":
        return f"vbit{float(t.vbit_angle):g}-{_mm(t.vbit_tip)}".replace(".", ",")
    if shape == "ball":
        return "esfera" + _mm(t.diameter)
    if shape == "laser":
        return "laser"
    return "fresa" + _mm(t.diameter)


def tool_label(job: Job) -> str:
    """Ferramenta(s) de um job em texto curto: ``broca0,9mm``, ``fresa0,1mm``, ``vbit30-0,1mm``.

    Várias ferramentas do mesmo tipo viram ``broca0,9+1,2mm``; tipos diferentes são unidos com ``+``.
    """
    tools = _tools(job)
    if not tools:
        return ""
    if len(tools) == 1:
        return _one_tool(tools[0])
    shapes = {getattr(t, "shape", "") for t in tools}
    if len(shapes) == 1 and shapes <= {"drill", "flat", "ball"}:
        prefix = {"drill": "broca", "flat": "fresa", "ball": "esfera"}[shapes.pop()]
        dias = sorted({round(float(t.diameter), 4) for t in tools})
        return prefix + "+".join(f"{d:g}".replace(".", ",") for d in dias) + "mm"
    return "+".join(_one_tool(t) for t in tools)


def _diameter(job: Job) -> float:
    tools = _tools(job)
    if not tools:
        return 0.0
    return min(float(t.diameter) for t in tools)


def render_name(pattern: str, fields: dict[str, str]) -> str:
    """Aplica o padrão; campos desconhecidos ficam como estão e separadores sobrando somem."""
    def sub(m: re.Match[str]) -> str:
        key = m.group(1).strip().lower()
        if key not in fields:
            return m.group(0)
        return str(fields[key]) or "\x00"          # campo vazio: marcado para levar o separador junto
    s = re.sub(r"\{([^{}]+)\}", sub, pattern or DEFAULT_PATTERN)
    s = re.sub(r"[ _\-.·]*\x00", "", s)           # "00_teste-borda_{ferramenta}" -> "00_teste-borda"
    return s.strip(" _-.·")


def _cfg(values: dict[str, Any] | None) -> dict[str, Any]:
    return NAMING_GROUP.validate(dict(values or {}))


def _width(count: int) -> int:
    return max(2, len(str(max(count, 0))))


def plan_names(jobs: Sequence[Job], values: dict[str, Any] | None = None,
               layer_names: dict[int, str] | None = None, project: str = "") -> list[NamedJob]:
    """Número e nome de cada job, na ordem de usinagem (lista já ordenada pelo número).

    Ordem: isolamento → limpeza → furos (menor diâmetro primeiro) → outros → recorte. Com
    ``drill_first`` os furos vêm antes do isolamento. Empates mantêm a ordem do projeto. A
    numeração começa em 01 (00 é reservado ao teste de borda).
    """
    s = _cfg(values)
    layer_names = layer_names or {}
    rank = dict(_RANK)
    if s["drill_first"]:
        rank["drilling"] = 5

    def key(item: tuple[int, Job]) -> tuple[float, float, int]:
        idx, job = item
        r = rank.get(job.operation, 50)
        d = _diameter(job) if job.operation == "drilling" else 0.0
        return (r, d, idx)

    ordered = sorted(enumerate(jobs), key=key)
    width = _width(len(ordered))
    out: list[NamedJob] = []
    for num, (_idx, job) in enumerate(ordered, start=1):
        op = s[_OP_KEY[job.operation]] if job.operation in _OP_KEY else s["op_other"]
        fields = {
            "n": f"{num:0{width}d}",
            "op": op,
            "ferramenta": tool_label(job),
            "diametro": _mm(_diameter(job)) if _tools(job) else "",
            "camada": layer_names.get(job.source_id, ""),
            "projeto": project,
        }
        out.append(NamedJob(job.id, num, render_name(s["pattern"], fields) or fields["n"]))
    return out


def frame_name(values: dict[str, Any] | None = None, total_jobs: int = 0, project: str = "") -> str:
    """Nome do arquivo 00 (teste de borda) com o mesmo padrão dos caminhos."""
    s = _cfg(values)
    fields = {"n": "0" * _width(total_jobs), "op": s["op_frame"], "ferramenta": "", "diametro": "",
              "camada": "", "projeto": project}
    return render_name(s["pattern"], fields) or fields["n"]
