"""Nomes padronizados dos caminhos/G-codes (brokcam.gcode.naming) e integração com o projeto."""
from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from brokcam.core.model import CutParams, Job, PathOp, Tool
from brokcam.gcode.naming import frame_name, plan_names, render_name, tool_label


def _job(op: str, *tools: Tool, source: int = 1) -> Job:
    return Job(name=f"{op} original", source_id=source, operation=op,
               ops=[PathOp("drill" if t.shape == "drill" else "mill", t, CutParams()) for t in tools])


def _jobs() -> list[Job]:
    return [
        _job("drilling", Tool(1.2, shape="drill")),
        _job("cutout", Tool(1.0, shape="flat")),
        _job("isolation", Tool(0.1, shape="flat")),
        _job("drilling", Tool(0.9, shape="drill")),
        _job("ncc", Tool(0.8, shape="flat")),
    ]


def test_ordem_de_usinagem_e_padrao():
    names = [n.name for n in plan_names(_jobs())]
    assert names == ["01_isolamento_fresa0,1mm", "02_limpeza_fresa0,8mm", "03_furo_broca0,9mm",
                     "04_furo_broca1,2mm", "05_recorte_fresa1mm"]


def test_furar_antes_e_padrao_personalizado():
    names = [n.name for n in plan_names(_jobs(), {"drill_first": True, "pattern": "{n} {op} {diametro}"})]
    assert names[:2] == ["01 furo 0,9mm", "02 furo 1,2mm"]
    assert names[-1] == "05 recorte 1mm"


def test_teste_de_borda_e_campos_vazios():
    assert frame_name(None, 5) == "00_teste-borda"
    assert render_name("{ferramenta}_{n}", {"n": "00", "ferramenta": ""}) == "00"
    assert render_name("{n}_{xyz}", {"n": "01"}) == "01_{xyz}"     # campo desconhecido fica


def test_rotulo_da_ferramenta():
    assert tool_label(_job("isolation", Tool(0.2, shape="vbit", vbit_angle=30, vbit_tip=0.1))) == "vbit30-0,1mm"
    assert tool_label(_job("ncc", Tool(0.8), Tool(0.3))) == "fresa0,3+0,8mm"


def test_mais_de_99_caminhos_usa_tres_digitos():
    jobs = [_job("drilling", Tool(0.5 + k / 100, shape="drill")) for k in range(120)]
    plan = plan_names(jobs)
    assert plan[0].name.startswith("001_") and plan[-1].name.startswith("120_")


def test_projeto_renumera_sem_mudar_nome_salvo(qapp=None):
    from PySide6.QtWidgets import QApplication
    QApplication.instance() or QApplication([])
    from brokcam.ui.project import JobEntry, Project

    p = Project()
    p.set_naming({"enabled": True})
    events: list[int] = []
    p.jobNamesChanged.connect(lambda: events.append(1))
    drill = JobEntry(_job("drilling", Tool(0.9, shape="drill")), 1)
    p.add_job(drill)
    assert drill.name == "01_furo_broca0,9mm"
    iso = JobEntry(_job("isolation", Tool(0.1)), 1)
    p.add_job(iso)
    assert iso.name.startswith("01_isolamento") and drill.name.startswith("02_furo")
    assert events, "renumerar outro caminho precisa avisar a interface"
    assert [j.id for j in p.jobs_in_order()] == [iso.id, drill.id]
    assert drill.job.name == "drilling original"          # o .bcam guarda o nome original
    p.remove_job(iso.id)
    assert drill.name.startswith("01_furo")
    p.set_naming({"enabled": False})
    assert drill.name == "drilling original"
