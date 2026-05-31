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


def build_assessment(failures: list) -> dict:
    return {
        "ok": len(failures) == 0,
        "blockingIssueCount": len(failures),
        "blockingIssues": [f.message for f in failures],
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


def raise_if_infeasible(failures: list) -> None:
    if failures:
        raise ProvidedLayoutPreflightError(build_assessment(failures))
