"""Rounding-deviation reporting.

Dispensers quantize transfer volumes (Echo to a 2.5 nL grid; iDOT to 0.01 µL via
its protocol writer), so a requested target concentration often cannot be hit
exactly. These pure helpers turn the *corrected* iMETA into a human-facing
summary, and propose the one lever software can pull — a different working volume.

Both derive from the same per-dispenser quantization the protocol uses, so the
summary, the iMETA, and the suggestion can never disagree.
"""
from __future__ import annotations

from typing import Optional

import pandas as pd

DEVIATION_THRESHOLD_PCT = 5.0


def quantize_volume_uL(dispenser, volume_uL: float) -> float:
    """The volume actually dispensed for an arbitrary requested volume: apply the
    increment grid (Echo), then the protocol's written precision. Idempotent on
    already-quantized rows, and correct for hypothetical (un-rounded) volumes."""
    incr = float(dispenser.spec.min_increment_nL)
    v = float(volume_uL)
    if incr > 0:
        v = round(v * 1000.0 / incr) * incr / 1000.0
    return dispenser.written_volume_uL(v)


def _deviation_pct(achieved: float, requested: float) -> float:
    if requested == 0:
        return 0.0
    return (achieved - requested) / requested * 100.0


def summarize_rounding_deviations(
    imeta_df: pd.DataFrame,
    *,
    threshold_pct: float = DEVIATION_THRESHOLD_PCT,
) -> dict:
    """Group compound dispenses by (requested, achieved) and report deviation.

    Returns a JSON-serializable dict:
      {threshold_pct, max_deviation_pct, threshold_exceeded,
       deviations: [{requested_uM, achieved_uM, deviation_pct, n_wells}, ...]}
    Ordered by requested concentration ascending.
    """
    empty = {
        "threshold_pct": threshold_pct,
        "max_deviation_pct": 0.0,
        "threshold_exceeded": False,
        "deviations": [],
    }
    if imeta_df is None or imeta_df.empty or "dispense_role" not in imeta_df.columns:
        return empty

    compounds = imeta_df[imeta_df["dispense_role"] == "compound"]
    if compounds.empty:
        return empty

    rows = []
    grouped = compounds.groupby(
        ["requested_concentration_uM", "achieved_concentration_uM"], sort=True
    )
    for (requested, achieved), grp in grouped:
        rows.append(
            {
                "requested_uM": float(requested),
                "achieved_uM": float(achieved),
                "deviation_pct": _deviation_pct(float(achieved), float(requested)),
                "n_wells": int(len(grp)),
            }
        )
    rows.sort(key=lambda r: r["requested_uM"])
    max_dev = max((abs(r["deviation_pct"]) for r in rows), default=0.0)
    return {
        "threshold_pct": threshold_pct,
        "max_deviation_pct": max_dev,
        "threshold_exceeded": max_dev > threshold_pct,
        "deviations": rows,
    }


def _transfer_uL(requested_uM: float, working_volume_uL: float, stock_mM: float) -> float:
    # requested_uM = stock_mM*1000 * vol_uL / V  ->  vol_uL = requested*V/(stock*1000)
    return requested_uM * working_volume_uL / (stock_mM * 1000.0)


def _max_deviation_at_volume(pairs, working_volume_uL, dispenser, min_nL, max_nL):
    """Max |deviation %| over (requested, stock) pairs at a candidate working
    volume, or None if any transfer would fall outside [min_nL, max_nL]."""
    worst = 0.0
    for requested_uM, stock_mM in pairs:
        if stock_mM <= 0 or requested_uM <= 0:
            continue
        ideal_uL = _transfer_uL(requested_uM, working_volume_uL, stock_mM)
        dispensed_uL = quantize_volume_uL(dispenser, ideal_uL)
        nL = dispensed_uL * 1000.0
        if nL < min_nL - 1e-9 or nL > max_nL + 1e-9:
            return None
        achieved = stock_mM * 1000.0 * dispensed_uL / working_volume_uL
        worst = max(worst, abs(_deviation_pct(achieved, requested_uM)))
    return worst


def suggest_working_volume(
    imeta_df: pd.DataFrame,
    *,
    current_volume_uL: float,
    dispenser,
    min_nL: float,
    max_nL: float,
    max_well_volume_uL: float,
    threshold_pct: float = DEVIATION_THRESHOLD_PCT,
    step_uL: float = 5.0,
) -> Optional[dict]:
    """Suggest a working volume that reduces max deviation, or None.

    Only suggests when the current volume's max deviation exceeds the threshold.
    Scans candidate volumes (step_uL grid) up to the target plate's well
    capacity, keeping the current stock assignment fixed (advisory — acting on it
    re-previews exactly). Prefers a volume that lands under the threshold and is
    closest to the current; otherwise the global minimum deviation. Returns
    {working_volume_ul, projected_max_deviation_pct} only if it beats current.
    """
    if imeta_df is None or imeta_df.empty or "dispense_role" not in imeta_df.columns:
        return None
    compounds = imeta_df[imeta_df["dispense_role"] == "compound"]
    if compounds.empty:
        return None

    pairs = sorted(
        {
            (float(r["requested_concentration_uM"]), float(r["source_plate_concentration_mM"]))
            for _, r in compounds.iterrows()
            if float(r["requested_concentration_uM"]) > 0
            and float(r["source_plate_concentration_mM"]) > 0
        }
    )
    if not pairs:
        return None

    current_dev = _max_deviation_at_volume(pairs, current_volume_uL, dispenser, min_nL, max_nL)
    if current_dev is None or current_dev <= threshold_pct:
        return None

    # Build candidate volumes on the step grid, within (0, well capacity].
    candidates = []
    v = step_uL
    while v <= max_well_volume_uL + 1e-9:
        if abs(v - current_volume_uL) > 1e-9:
            dev = _max_deviation_at_volume(pairs, v, dispenser, min_nL, max_nL)
            if dev is not None:
                candidates.append((v, dev))
        v += step_uL
    if not candidates:
        return None

    under = [c for c in candidates if c[1] <= threshold_pct]
    if under:
        best = min(under, key=lambda c: (abs(c[0] - current_volume_uL), c[0]))
    else:
        best = min(candidates, key=lambda c: (c[1], abs(c[0] - current_volume_uL)))

    if best[1] >= current_dev:
        return None
    return {
        "working_volume_ul": float(best[0]),
        "projected_max_deviation_pct": float(best[1]),
    }


__all__ = [
    "DEVIATION_THRESHOLD_PCT",
    "quantize_volume_uL",
    "summarize_rounding_deviations",
    "suggest_working_volume",
]
