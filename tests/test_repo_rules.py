"""Executable repository rule gates (prose-to-checks).

Every mechanically enforceable rule lives here rather than as prose in AGENTS.md/CLAUDE.md.
"""

from __future__ import annotations

import ast
import dataclasses
import json
import re
import struct
import sys

try:
    import tomllib
except ModuleNotFoundError:  # Python < 3.11
    import tomli as tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src" / "banddoctor"
SCRIPTS = ROOT / "scripts"
sys.path.insert(0, str(SCRIPTS))

import figstyle  # noqa: E402
import sync_space  # noqa: E402

from banddoctor import AuditConfig, SourceMeta, check_header  # noqa: E402
from banddoctor.core import normalize_units  # noqa: E402
from banddoctor.render import PALETTE as RENDER_PALETTE  # noqa: E402


def test_core_has_zero_third_party_dependencies():
    pyproj = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    assert pyproj["project"]["dependencies"] == []
    allowed = set(sys.stdlib_module_names) | {"banddoctor"}
    for path in sorted(SRC.glob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    assert alias.name.split(".")[0] in allowed, f"{path.name} imports {alias.name}"
            elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                assert node.module.split(".")[0] in allowed, f"{path.name} imports {node.module}"


def test_core_config_free_of_ablation_switches():
    fields = [f.name for f in dataclasses.fields(AuditConfig)]
    assert fields == ["pass_coverage", "fail_coverage", "fail_shift"]


def test_no_silent_unit_guessing():
    assert normalize_units(None) is None
    assert normalize_units("") is None
    issues = check_header(SourceMeta([400.0, 500.0, 600.0], units=None, bands=3))
    assert any(i.code == "UNITS_MISSING" and i.blocking for i in issues)


def test_shared_palette_consistent_across_svg_figures_and_space():
    keys = ("PASS", "WARN", "FAIL", "support", "gap", "ink", "muted", "grid", "valid")
    for k in keys:
        assert figstyle.PALETTE[k].upper() == RENDER_PALETTE[k].upper(), f"figstyle mismatch for {k}"

    js_text = (ROOT / "space" / "engine.js").read_text(encoding="utf-8")
    for k in keys:
        m = re.search(rf'\b{k}:\s*"(#[0-9A-Fa-f]{{6}})"', js_text)
        assert m, f"space/engine.js missing PALETTE.{k}"
        assert m.group(1).upper() == RENDER_PALETTE[k].upper(), f"engine.js mismatch for {k}"

    css_text = (ROOT / "space" / "style.css").read_text(encoding="utf-8")
    css_map = {k: f"--{k.lower()}" for k in keys}
    for k, var in css_map.items():
        m = re.search(rf"{re.escape(var)}:\s*(#[0-9A-Fa-f]{{6}})\s*;", css_text)
        assert m, f"space/style.css missing {var}"
        assert m.group(1).upper() == RENDER_PALETTE[k].upper(), f"style.css mismatch for {k}"


def test_space_data_in_sync_with_sensors_and_examples():
    actual = (ROOT / "space" / "data.js").read_text(encoding="utf-8")
    expected = sync_space.build_payload()
    assert actual == expected, "space/data.js is stale; run `python scripts/sync_space.py`"


def test_examples_and_expected_json_match_bijectively():
    exp = json.loads((ROOT / "examples" / "expected.json").read_text(encoding="utf-8"))
    on_disk = {f"{group}/{p.name}" for group in ("healthy", "broken") for p in (ROOT / "examples" / group).glob("*")}
    assert set(exp) == on_disk


def _png_dpi(path: Path) -> tuple[float, float]:
    data = path.read_bytes()
    assert data[:8] == b"\x89PNG\r\n\x1a\n"
    pos = 8
    while pos < len(data):
        length = struct.unpack(">I", data[pos : pos + 4])[0]
        ctype = data[pos + 4 : pos + 8]
        if ctype == b"pHYs":
            xppm, yppm, unit = struct.unpack(">IIB", data[pos + 8 : pos + 17])
            assert unit == 1, f"{path.name}: PNG pHYs unit is not meters"
            return xppm * 0.0254, yppm * 0.0254
        pos += 12 + length
    raise AssertionError(f"{path.name}: missing pHYs DPI chunk")


def test_figures_have_800dpi_png_and_eps_pairs():
    fig_dir = ROOT / "assets" / "figures"
    pngs = sorted(fig_dir.glob("*.png"))
    assert len(pngs) >= 4
    for png in pngs:
        eps = png.with_suffix(".eps")
        assert eps.exists() and eps.stat().st_size > 1024, f"missing/empty EPS for {png.name}"
        dx, dy = _png_dpi(png)
        assert dx >= 799.0 and dy >= 799.0, f"{png.name}: expected 800 dpi, got {dx:.1f}x{dy:.1f}"


def test_frozen_reference_oracle_intact():
    ref_dir = ROOT / "benchmarks" / "reference" / "banddoctor_ref"
    assert len(list(ref_dir.glob("*.py"))) == 12
    pyproj = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    assert "benchmarks/reference" in pyproj["tool"]["ruff"]["extend-exclude"]


def test_disclosure_isolated_from_main_docs():
    assert (ROOT / "补充声明.txt").exists()
    forbidden = ("补充声明", "详见声明", "另附说明")
    for rel in ("README.md", "README.zh-CN.md", "docs/experiment_report.md"):
        text = (ROOT / rel).read_text(encoding="utf-8")
        for token in forbidden:
            assert token not in text, f"{rel} must not reference {token!r}"


def test_agent_guides_present_synced_and_concise():
    a = (ROOT / "AGENTS.md").read_text(encoding="utf-8")
    c = (ROOT / "CLAUDE.md").read_text(encoding="utf-8")
    assert a == c, "AGENTS.md and CLAUDE.md must stay identical"
    assert len(a.splitlines()) <= 60, "Keep AGENTS.md/CLAUDE.md concise; move mechanical checks into tests"


def test_document_figures_resolve_from_each_markdown_file():
    for document in (ROOT / "README.md", ROOT / "README.zh-CN.md", ROOT / "docs/experiment_report.md"):
        text = document.read_text(encoding="utf-8")
        figures = re.findall(r"!\[[^\]]*\]\(([^)\s]+)\)", text)
        figures.extend(re.findall(r'<img\b[^>]*\bsrc="([^"]+)"', text))
        for href in figures:
            if href.startswith(("http://", "https://")):
                continue
            image = (document.parent / href).resolve()
            assert image.is_relative_to(ROOT) and image.is_file(), f"{document.name}: missing {href}"
