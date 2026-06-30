"""Pure allocator for the source-of-truth path (Approach A).

No I/O. Given a compound's target demands and the physically-provided stock
wells, assign each demand to the LOWEST adequate concentration that still has
volume, escalating to higher concentrations when a tier runs dry, pooling
multiple same-concentration wells. Reports precise failures; never silently
truncates.
"""
from __future__ import annotations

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
    # Banker's rounding (round-half-to-even) to match the downstream shared
    # apply_dispenser_increment (numpy/pandas .round()); keeping them identical
    # prevents the allocator's feasibility estimate diverging from the written volume.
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


def plan_compound_allocation(compound: str, demands: list, stocks: list, c: Constraints) -> AllocationResult:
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
        _summarize_failures(compound, undispensed, stocks, wells_by_conc, c, hi_nL, result)
    return result


def _summarize_failures(compound, undispensed, stocks, wells_by_conc, c, hi_nL, result):
    """Classify why demands could not be placed and emit user-facing failures.

    Two disjoint buckets:
      - per-transfer infeasible (no concentration lands the rounded volume in
        [min, hi]): 'below_min' if even the highest conc is too small, else
        'above_max'.
      - per-transfer feasible somewhere, but no well had remaining volume:
        'insufficient_volume', with required vs available numbers.
    """
    concs = sorted({s.conc_mM for s in stocks})
    highest = concs[-1] if concs else 0.0
    lowest = concs[0] if concs else 0.0

    below_min, above_max, volume_short = [], [], []
    for demand, any_tier_feasible in undispensed:
        if any_tier_feasible:
            volume_short.append(demand)
        else:
            v_high = _round_nL(_transfer_nL(demand.target_conc_uM, c.final_volume_uL, highest), c.increment_nL) if highest else 0.0
            if v_high < c.min_nL:
                below_min.append(demand)
            else:
                # Keep the smallest feasible transfer (highest stock) so we can tell
                # cap-binding (raising the cap fixes it) from hardware-max-binding.
                above_max.append((demand, v_high))

    if below_min:
        wells = [d.target_well for d in below_min]
        result.failures.append(CompoundFailure(
            compound=compound, kind="below_min",
            message=(f'{compound}: target concentration too low to dispense from your '
                     f'provided stock(s). Even your highest stock ({highest:g} mM) needs '
                     f'< {c.min_nL:g} nL per well — below the dispenser minimum. '
                     f'{len(wells)} target well(s) affected. Provide a lower-concentration '
                     f'stock or raise the target.'),
            undispensed_wells=wells,
        ))
    if above_max:
        wells = [d.target_well for d, _ in above_max]
        # Cap-binding demands fit the hardware max but exceed the solvent cap —
        # raising the cap to cover the largest required transfer makes them
        # feasible. required_uL carries that volume so the runner can derive the
        # exact required cap %. None ⇒ even the hardware max is exceeded (a
        # higher-concentration stock is the only fix).
        cap_binding = [v for _, v in above_max if v <= c.max_nL + 1e-9]
        required_uL = (max(cap_binding) / 1000.0) if cap_binding else None
        result.failures.append(CompoundFailure(
            compound=compound, kind="above_max",
            message=(f'{compound}: target requires more volume than allowed even from your '
                     f'lowest stock ({lowest:g} mM) — exceeds the dispenser max / solvent cap. '
                     f'{len(wells)} target well(s) affected. Provide a higher-concentration '
                     f'stock or raise the solvent cap.'),
            required_uL=required_uL,
            undispensed_wells=wells,
        ))
    if volume_short:
        required = 0.0
        for d in volume_short:
            best = None
            for conc in concs:
                v_nL = _round_nL(_transfer_nL(d.target_conc_uM, c.final_volume_uL, conc), c.increment_nL)
                if c.min_nL <= v_nL <= hi_nL:
                    best = v_nL / 1000.0  # ascending loop -> last feasible is smallest volume
            if best is not None:
                required += best
        available = sum(ledger[1] for ws in wells_by_conc.values() for ledger in ws)
        wells = [d.target_well for d in volume_short]
        result.failures.append(CompoundFailure(
            compound=compound, kind="insufficient_volume",
            message=(f'{compound}: not enough volume in your source wells. '
                     f'{len(wells)} target well(s) could not be filled; they need at least '
                     f'{required:.3f} µL more of {compound}, but only {available:.3f} µL '
                     f'remains unused across its wells. Add more volume to the source plate, or '
                     f'reduce the number of target wells.'),
            required_uL=required, available_uL=available, undispensed_wells=wells,
        ))


@dataclass(frozen=True)
class SolventTopup:
    target_plate: str
    target_well: str
    volume_uL: float  # already-computed top-up amount for this target well


def parse_provided_stocks(layout_df, *, dead_volume_uL):
    """Split a new-shape source layout into compound stocks and pure-solvent wells.

    Returns (stocks_by_compound_key, pure_by_solvent_key). usable_uL =
    volume_uL - dead_volume_uL (clamped at 0). Compound rows have conc_mM > 0;
    pure-solvent rows have conc_mM == 0 (cmpdname == solvent).
    """
    from ..solvents import label_key

    stocks_by_compound: dict = {}
    pure_by_solvent: dict = {}
    for row in layout_df.itertuples(index=False):
        usable = max(0.0, float(row.volume_uL) - float(dead_volume_uL))
        stock = ProvidedStock(
            conc_mM=float(row.conc_mM),
            source_plate=str(row.source_plate).strip(),
            source_well=str(row.source_well).strip(),
            usable_uL=usable,
        )
        if float(row.conc_mM) == 0.0:
            pure_by_solvent.setdefault(label_key(str(row.solvent)), []).append(stock)
        else:
            stocks_by_compound.setdefault(label_key(str(row.cmpdname)), []).append(stock)
    return stocks_by_compound, pure_by_solvent


def plan_solvent_allocation(solvent: str, topups: list, pure_wells: list, c: Constraints) -> AllocationResult:
    """Assign per-target-well solvent top-ups to pure-solvent wells (conc 0).

    Pools across wells (stable order). Enforces per-transfer max (a single
    top-up above max can't be placed) and cumulative volume. Per-transfer MIN
    is intentionally NOT enforced — matching the meta path, which lets small
    normalization top-ups through; increment rounding is applied downstream by
    the shared apply_dispenser_increment.
    """
    result = AllocationResult()
    ledger = [[s, s.usable_uL] for s in sorted(pure_wells, key=lambda s: _well_sort_key(s.source_well))]
    too_big = []
    volume_short = []
    for t in sorted(topups, key=lambda t: (t.target_plate, _well_sort_key(t.target_well))):
        if t.volume_uL * 1000.0 > c.max_nL + 1e-9:
            too_big.append(t)
            continue
        placed = False
        for entry in ledger:
            stock, remaining = entry
            if remaining + 1e-12 >= t.volume_uL:
                entry[1] = remaining - t.volume_uL
                result.assignments.append(Assignment(
                    target_plate=t.target_plate, target_well=t.target_well,
                    source_plate=stock.source_plate, source_well=stock.source_well,
                    stock_mM=0.0, volume_uL=t.volume_uL,
                ))
                placed = True
                break
        if not placed:
            volume_short.append(t)
    if too_big:
        result.failures.append(CompoundFailure(
            compound=solvent, kind="above_max",
            message=(f'Pure {solvent}: {len(too_big)} target well(s) require a single top-up '
                     f'that exceeds the dispenser maximum ({c.max_nL:g} nL). Reduce the target '
                     f'concentration or raise the working volume to bring each top-up within the '
                     f'dispenser limit.'),
            undispensed_wells=[t.target_well for t in too_big],
        ))
    if volume_short:
        required = sum(t.volume_uL for t in volume_short)
        available = sum(entry[1] for entry in ledger)
        result.failures.append(CompoundFailure(
            compound=solvent, kind="insufficient_volume",
            message=(f'Pure {solvent}: not enough carrier volume for normalization top-ups. '
                     f'{len(volume_short)} target well(s) need {required:.3f} µL more {solvent}, '
                     f'but only {available:.3f} µL remains in your pure-{solvent} well(s). '
                     f'Add more {solvent}, or reduce target wells.'),
            required_uL=required, available_uL=available,
            undispensed_wells=[t.target_well for t in volume_short],
        ))
    return result
