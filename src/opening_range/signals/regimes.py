"""Width → regime assignment. Each band includes its upper bound."""

from __future__ import annotations

from opening_range.config import get_config

REGIME_NAMES = [f"R{i}" for i in range(1, 10)]

# Control mappings: effective rule regime per assigned regime.
NO_SPLIT: dict[str, str] = {r: "R1" for r in REGIME_NAMES}
THREE_BAND: dict[str, str] = {
    "R1": "R1",
    "R2": "R1",
    "R3": "R3",
    "R4": "R3",
    "R5": "R3",
    "R6": "R3",
    "R7": "R3",
    "R8": "R8",
    "R9": "R8",
}


def band_edges() -> list[tuple[str, float, float]]:
    """(regime, min_width_exclusive, max_width_inclusive) from config."""
    cfg = get_config().section("regimes")
    edges = []
    for name in REGIME_NAMES:
        spec = cfg.get(name, {})
        lo = float(spec.get("min_width", 0.0))
        hi = float(spec.get("max_width", float("inf")))
        edges.append((name, lo, hi))
    return edges


def assign_regime(width: float, mapping: dict[str, str] | None = None) -> str:
    for name, lo, hi in band_edges():
        if lo < width <= hi or (name == "R1" and width <= hi):
            return mapping.get(name, name) if mapping else name
    return "R9" if mapping is None else mapping.get("R9", "R9")
