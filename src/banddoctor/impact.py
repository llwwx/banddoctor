"""Compare two audits of one source with and without an extra bad-band mask."""

from __future__ import annotations

from .core import Report


def compare(original: Report, masked: Report) -> dict:
    """Keep blocked coverage unknown. Pair response curves by order, even for repeated names."""
    if "blocked" in (original.mode, masked.mode):
        return {"comparable": False, "removed": None, "changes": []}
    changes = []
    for before, after in zip(original.bands, masked.bands, strict=True):
        if before.verdict == after.verdict and abs(before.coverage - after.coverage) <= 1e-12:
            continue
        changes.append(
            {
                "name": after.name,
                "before": before.verdict,
                "after": after.verdict,
                "coverage_before": before.coverage,
                "coverage_after": after.coverage,
            }
        )
    return {"comparable": True, "removed": original.n_valid - masked.n_valid, "changes": changes}


def render_impact(impact: dict) -> str:
    if not impact["comparable"]:
        return "mask impact: unavailable (blocked header)"
    changes = impact["changes"]
    lines = [f"mask impact: {impact['removed']} newly masked, {len(changes)} targets changed"]
    for row in changes:
        lines.append(
            f"  {row['name']}: {row['before']} {row['coverage_before']:.2%} -> "
            f"{row['after']} {row['coverage_after']:.2%}"
        )
    return "\n".join(lines)
