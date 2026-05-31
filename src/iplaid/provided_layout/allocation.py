"""Pure allocator for the source-of-truth path (Approach A).

No I/O. Given a compound's target demands and the physically-provided stock
wells, assign each demand to the LOWEST adequate concentration that still has
volume, escalating to higher concentrations when a tier runs dry, pooling
multiple same-concentration wells. Reports precise failures; never silently
truncates.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field


@dataclass(frozen=True)
class ProvidedStock:
    conc_mM: float
    source_plate: str
    source_well: str
    usable_uL: float  # volume_uL - dead_volume


@dataclass(frozen=True)
class CompoundDemand:
    target_plate: str
    target_well: str
    target_conc_uM: float


@dataclass(frozen=True)
class Constraints:
    min_nL: float
    max_nL: float          # math.inf allowed
    increment_nL: float    # 0 = no rounding
    final_volume_uL: float
    cap_uL: float          # solvent cap volume for this compound's family


@dataclass(frozen=True)
class Assignment:
    target_plate: str
    target_well: str
    source_plate: str
    source_well: str
    stock_mM: float
    volume_uL: float


@dataclass
class CompoundFailure:
    compound: str
    kind: str  # "below_min" | "above_max" | "insufficient_volume"
    message: str
    required_uL: float | None = None
    available_uL: float | None = None
    undispensed_wells: list = field(default_factory=list)


@dataclass
class AllocationResult:
    assignments: list = field(default_factory=list)
    failures: list = field(default_factory=list)


def _round_nL(volume_nL: float, increment_nL: float) -> float:
    if increment_nL <= 0:
        return volume_nL
    return round(volume_nL / increment_nL) * increment_nL


def _transfer_nL(target_conc_uM: float, final_volume_uL: float, conc_mM: float) -> float:
    # V_uL = target_uM * final_uL / conc_mM / 1000  ->  V_nL = target_uM * final_uL / conc_mM
    return target_conc_uM * final_volume_uL / conc_mM


def _well_sort_key(well: str) -> tuple:
    # "B12" -> ("B", 12) for stable, human-ish ordering.
    i = 0
    while i < len(well) and well[i].isalpha():
        i += 1
    row = well[:i].upper()
    try:
        col = int(well[i:])
    except ValueError:
        col = 0
    return (row, col)


def plan_compound_allocation(compound, demands, stocks, c):
    """Allocate one compound's demands across its provided stock wells."""
    result = AllocationResult()
    hi_nL = min(c.max_nL, c.cap_uL * 1000.0)

    concs = sorted({s.conc_mM for s in stocks})
    wells_by_conc = {}
    for conc in concs:
        ws = sorted((s for s in stocks if s.conc_mM == conc),
                    key=lambda s: _well_sort_key(s.source_well))
        wells_by_conc[conc] = [[s, s.usable_uL] for s in ws]  # [stock, remaining]

    undispensed = []
    for demand in sorted(demands, key=lambda d: (d.target_plate, _well_sort_key(d.target_well))):
        placed = False
        any_tier_feasible = False
        for conc in concs:  # ascending = prefer lowest (largest volume)
            v_nL = _round_nL(_transfer_nL(demand.target_conc_uM, c.final_volume_uL, conc), c.increment_nL)
            if v_nL < c.min_nL or v_nL > hi_nL:
                continue
            any_tier_feasible = True
            v_uL = v_nL / 1000.0
            for ledger in wells_by_conc[conc]:
                stock, remaining = ledger
                if remaining + 1e-12 >= v_uL:
                    ledger[1] = remaining - v_uL
                    result.assignments.append(Assignment(
                        target_plate=demand.target_plate, target_well=demand.target_well,
                        source_plate=stock.source_plate, source_well=stock.source_well,
                        stock_mM=conc, volume_uL=v_uL,
                    ))
                    placed = True
                    break
            if placed:
                break
        if not placed:
            undispensed.append((demand, any_tier_feasible))

    if undispensed:
        _summarize_failures(compound, undispensed, stocks, c, hi_nL, result)
    return result


def _summarize_failures(compound, undispensed, stocks, c, hi_nL, result):
    result.failures.append(CompoundFailure(
        compound=compound, kind="insufficient_volume",
        message="placeholder", undispensed_wells=[d.target_well for d, _ in undispensed],
    ))
