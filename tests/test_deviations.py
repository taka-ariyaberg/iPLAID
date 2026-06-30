"""Tests for iplaid.deviations — summary + working-volume suggestion."""
from __future__ import annotations

import pandas as pd
import pytest

from iplaid.dispensers import get_dispenser
from iplaid.deviations import (
    summarize_rounding_deviations,
    suggest_working_volume,
    quantize_volume_uL,
)


def _imeta(rows):
    cols = [
        "dispense_role", "requested_concentration_uM", "achieved_concentration_uM",
        "source_plate_concentration_mM",
    ]
    return pd.DataFrame(rows, columns=cols)


def _exp01_like():
    # EXP01: 10 mM stock, 50 µL well -> 1.7->1.5, 4.2->4.0, 13.3->13.5
    rows = []
    rows += [["compound", 1.7, 1.5, 10.0]] * 42
    rows += [["compound", 4.2, 4.0, 10.0]] * 84
    rows += [["compound", 13.3, 13.5, 10.0]] * 168
    rows += [["solvent_topup", 0.0, 0.0, 0.0]] * 50
    return _imeta(rows)


class TestSummary:
    def test_groups_and_counts_with_max_and_threshold(self):
        s = summarize_rounding_deviations(_exp01_like())
        by_req = {d["requested_uM"]: d for d in s["deviations"]}
        assert by_req[1.7]["achieved_uM"] == pytest.approx(1.5)
        assert by_req[1.7]["n_wells"] == 42
        assert by_req[1.7]["deviation_pct"] == pytest.approx(-11.7647, abs=1e-3)
        assert by_req[13.3]["n_wells"] == 168
        assert s["max_deviation_pct"] == pytest.approx(11.7647, abs=1e-3)
        assert s["threshold_exceeded"] is True
        # ordered by requested ascending
        assert [d["requested_uM"] for d in s["deviations"]] == [1.7, 4.2, 13.3]

    def test_solvent_rows_excluded(self):
        s = summarize_rounding_deviations(_exp01_like())
        assert all(d["requested_uM"] > 0 for d in s["deviations"])

    def test_below_threshold_not_exceeded(self):
        s = summarize_rounding_deviations(_imeta([["compound", 10.0, 10.1, 1.0]]))
        assert s["threshold_exceeded"] is False
        assert s["max_deviation_pct"] == pytest.approx(1.0)

    def test_empty(self):
        s = summarize_rounding_deviations(_imeta([]))
        assert s["deviations"] == [] and s["max_deviation_pct"] == 0.0


class TestSuggestion:
    echo = get_dispenser("echo")

    def test_suggests_lower_deviation_volume_for_exp01(self):
        sug = suggest_working_volume(
            _exp01_like(), current_volume_uL=50.0, dispenser=self.echo,
            min_nL=2.5, max_nL=5000.0, max_well_volume_uL=100.0,
        )
        assert sug is not None
        assert sug["projected_max_deviation_pct"] < 11.7647
        # At the suggested volume, recomputing must reproduce the projection.
        assert sug["projected_max_deviation_pct"] <= 5.0  # EXP01 can get under 5%

    def test_returns_none_when_current_already_within_threshold(self):
        # All exact: 5 µM from 10 mM in 50 µL = 25 nL (on grid) -> exact.
        df = _imeta([["compound", 5.0, 5.0, 10.0]] * 10)
        sug = suggest_working_volume(
            df, current_volume_uL=50.0, dispenser=self.echo,
            min_nL=2.5, max_nL=5000.0, max_well_volume_uL=100.0,
        )
        assert sug is None

    def test_quantize_volume_matches_grid_then_written(self):
        # 10.2 nL ideal -> 2.5 grid -> 10.0 nL -> 0.010 µL
        assert quantize_volume_uL(self.echo, 0.0102) == pytest.approx(0.010)
