import pytest
from iplaid.provided_layout.allocation import CompoundFailure
from iplaid.provided_layout.preflight import (
    ProvidedLayoutPreflightError, raise_if_infeasible,
)


def test_no_failures_does_not_raise():
    raise_if_infeasible([])  # no-op


def test_assessment_has_every_field_the_frontend_renders_unguarded():
    """ResultsPage.tsx reads these fields without null-guards; all must be present
    or a blocked provided-layout run crashes the results view."""
    from iplaid.provided_layout.preflight import build_assessment
    a = build_assessment([CompoundFailure(compound="X", kind="below_min", message="m",
                                          undispensed_wells=["B1"])])
    for key in ("summary", "warnings", "blockingIssues", "requirements",
                "capRecommendations", "solventFamilies"):
        assert key in a, f"missing {key}"
    for key in ("uniqueCompoundTargets", "solventFamilyCount"):
        assert key in a["summary"], f"missing summary.{key}"
    for key in ("warnings", "blockingIssues", "requirements", "capRecommendations", "solventFamilies"):
        assert isinstance(a[key], list)


def test_failures_raise_structured_error():
    fails = [CompoundFailure(compound="Dasatinib", kind="insufficient_volume",
                             message="needs more", required_uL=6.0, available_uL=0.1,
                             undispensed_wells=["B1", "B2"])]
    with pytest.raises(ProvidedLayoutPreflightError) as exc:
        raise_if_infeasible(fails)
    a = exc.value.assessment
    assert a["ok"] is False
    assert a["blockingIssueCount"] == 1
    assert "needs more" in a["blockingIssues"][0]
    assert a["details"][0]["compound"] == "Dasatinib"
    assert a["details"][0]["undispensedWells"] == ["B1", "B2"]
