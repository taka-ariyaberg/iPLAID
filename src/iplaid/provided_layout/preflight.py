"""Blocking preflight for the source-of-truth path.

Turns allocator failures into a structured, frontend-friendly assessment and
raises before any protocol is written. Mirrors the shape of the meta path's
PreflightAssessmentError (an `.assessment` dict) so the FastAPI layer can render
both with one code path.
"""
from __future__ import annotations


class ProvidedLayoutPreflightError(ValueError):
    def __init__(self, assessment: dict):
        self.assessment = assessment
        n = assessment.get("blockingIssueCount", 0)
        super().__init__(f"Source-plate layout is infeasible: {n} blocking issue"
                         f"{'' if n == 1 else 's'}.")


def build_assessment(failures: list, cap_recommendations: list | None = None) -> dict:
    # Shape parity with the meta path's PreflightAssessment. The shared frontend
    # ResultsPage renderer reads assessment.summary.{uniqueCompoundTargets,
    # solventFamilyCount}, .warnings, .requirements, .capRecommendations,
    # .solventFamilies UNGUARDED — so every one of those keys must be present or a
    # blocked provided-layout run crashes the results view. `details` is an extra
    # field the meta shape lacks; the renderer ignores it, our API consumers use it.
    n = len(failures)
    return {
        "ok": n == 0,
        "summary": {
            "compoundRowsChecked": 0,
            "uniqueCompoundTargets": 0,
            "solventFamilyCount": 0,
            "warningCount": 0,
            "blockingIssueCount": n,
        },
        "warnings": [],
        "blockingIssueCount": n,
        "blockingIssues": [f.message for f in failures],
        "requirements": [],
        "capRecommendations": cap_recommendations or [],
        "solventFamilies": [],
        "details": [
            {
                "compound": f.compound,
                "kind": f.kind,
                "requiredUl": f.required_uL,
                "availableUl": f.available_uL,
                "undispensedWells": list(f.undispensed_wells),
            }
            for f in failures
        ],
    }


def raise_if_infeasible(failures: list, cap_recommendations: list | None = None) -> None:
    if failures:
        raise ProvidedLayoutPreflightError(build_assessment(failures, cap_recommendations))
