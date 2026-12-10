"""Conversão do G-code GRBL do BrokCAM para o NC Code da Roland MDX-40A."""
from __future__ import annotations

import re

import numpy as np

from brokcam.core.model import CutParams, Job, PathOp, Tool
from brokcam.gcode import generate_program
from brokcam.gcode.roland import convert, to_roland_text
from brokcam.machine.mdx._rollingmill.cutjob import check_nc, parse_nc_blocks

SQUARE = np.array([[0, 0], [10, 0], [10, 10], [0, 10], [0, 0]], dtype=float)


def two_tool_program() -> str:
    iso = Job("iso", 1, [PathOp("mill", Tool(0.2, "V-bit", 1, "vbit"), CutParams(), paths=[SQUARE], label="iso")])
    drill = Job("furos", 2, [PathOp("drill", Tool(0.8, "Broca", 2, "drill"), CutParams(cut_z=-1.8),
                                    points=np.array([[1, 1], [5, 5]], dtype=float))])
    return generate_program([iso, drill])


def texts(seg) -> list[str]:  # type: ignore[no-untyped-def]
    return [ln.text for ln in seg.lines]


def test_basic_rules():
    p = convert(["G21 G90 G94 G17", "M3 S10000", "G4 P1.5", "G0 X1 Y2.25", "G1 Z-0.1234 F60",
                 "X5", "M5", "M2"])
    assert p.ok, p.errors
    t = texts(p.segments[0])
    assert t[0] == "%"
    assert t[1] == "G21 G90 G17 G54"
    assert "G21 G90 G17" in t                       # G94 removido
    assert "S10000 M03" in t
    assert "G04 P1500" in t                         # P do GRBL (s) → ms inteiros
    assert "G00 X1.0 Y2.25" in t
    assert "G01 Z-0.123 F60.0" in t                 # 3 casas, ponto decimal sempre
    assert "G01 X5.0" in t                          # movimento modal ganha o G explícito
    assert t[-1] == "M02"
    assert any("G94" in w for w in p.warnings)


def test_generated_program_passes_vendored_lint():
    p = convert(two_tool_program())
    assert p.ok, p.errors
    assert len(p.segments) == 2                     # dividido na troca de ferramenta (M0)
    for seg in p.segments:
        blocks = parse_nc_blocks(seg.text().encode("ascii"))
        assert not list(check_nc(blocks)), seg.text()
        t = texts(seg)
        assert t[0] == "%" and t[-1] in ("M02", "M30")
        assert not any(re.search(r"\b[TGM]\d\b(?!\.)", x) for x in t)     # nada com 1 dígito
        assert not any(x.startswith("T") or " T" in x for x in t)
    second = p.segments[1]
    assert "Troque para T2" in second.pause_before
    assert second.pause_line > 0
    assert any(x.startswith("G01") and "F60.0" in x for x in texts(second))


def test_segment_restores_feed_when_missing():
    p = convert(["M3 S9000", "G1 X1 F300", "M5", "M0", "M3 S9000", "G1 X2", "M2"])
    assert p.ok, p.errors
    assert "G01 X2.0 F300.0" in texts(p.segments[1])


def test_segment_restores_spindle_if_left_on():
    p = convert(["M3 S9000", "G1 X1 F300", "M0", "G1 X2", "M2"])
    assert p.ok, p.errors
    t = texts(p.segments[1])
    assert t[2] == "S9000 M03" and t[3].startswith("G04 P")


def test_errors_are_reported_with_line_numbers():
    p = convert(["G21", "$H", "G38.2 Z-5 F50", "M4 S9000", "G1 X1 F100", "M8", "M2"])
    assert not p.ok
    joined = "\n".join(p.errors)
    assert "Linha 2" in joined and "$" in joined
    assert "Linha 3" in joined and "G38.2" in joined
    assert "Linha 4" in joined and "M4" in joined
    assert "Linha 5" in joined and "spindle desligado" in joined
    assert any("M8" in w for w in p.warnings)


def test_rpm_clamped_and_end_added():
    p = convert(["M3 S30000", "G1 X1 F100"])
    assert p.ok
    t = texts(p.segments[0])
    assert "S15000 M03" in t
    assert t[-2:] == ["M05", "M02"]
    assert any("15000" in w for w in p.warnings) and any("M02" in w for w in p.warnings)


def test_file_export_keeps_pause_as_m00():
    text, prog = to_roland_text(two_tool_program())
    assert len(prog.segments) == 1
    assert "\nM00\n" in text
    assert text.startswith("%\n") and text.rstrip().endswith("M02")


def test_pause_just_before_end_does_not_create_empty_segment():
    p = convert(["M3 S9000", "G1 X1 F100", "M5", "M0", "M2"])
    assert p.ok
    assert len(p.segments) == 1
