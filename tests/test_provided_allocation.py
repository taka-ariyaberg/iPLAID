import math
from iplaid.provided_layout.allocation import (
    ProvidedStock, CompoundDemand, Constraints, plan_compound_allocation,
)


def _c(min_nL=2.5, max_nL=5000.0, increment_nL=0.0, final_volume_uL=40.0, cap_uL=0.4):
    return Constraints(min_nL=min_nL, max_nL=max_nL, increment_nL=increment_nL,
                       final_volume_uL=final_volume_uL, cap_uL=cap_uL)


def test_single_stock_single_demand_feasible():
    stocks = [ProvidedStock(conc_mM=10.0, source_plate="SRC", source_well="A1", usable_uL=5.0)]
    demands = [CompoundDemand(target_plate="P1", target_well="B2", target_conc_uM=10.0)]
    result = plan_compound_allocation("Cpd", demands, stocks, _c())
    assert result.failures == []
    assert len(result.assignments) == 1
    a = result.assignments[0]
    assert a.source_well == "A1"
    assert a.stock_mM == 10.0
    assert math.isclose(a.volume_uL, 0.04, rel_tol=1e-9)


def test_pooling_across_same_conc_wells():
    stocks = [
        ProvidedStock(10.0, "SRC", "A1", usable_uL=4.0),
        ProvidedStock(10.0, "SRC", "A2", usable_uL=4.0),
    ]
    demands = [
        CompoundDemand("P1", "B1", 750.0),
        CompoundDemand("P1", "B2", 750.0),
    ]
    result = plan_compound_allocation("Cpd", demands, stocks, _c(max_nL=40000.0, cap_uL=40.0))
    assert result.failures == []
    wells = sorted(a.source_well for a in result.assignments)
    assert wells == ["A1", "A2"]
