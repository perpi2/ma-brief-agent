from __future__ import annotations

import re
from typing import List

from .models import CompanyDossier, VerificationReport

CITATION_PATTERN = re.compile(r"\[Source\s+(\d+)\]")


def verify_analysis(analysis_text: str, dossier: CompanyDossier) -> VerificationReport:
    """Check that citations in the generated brief map to actual retrieved sources."""
    valid_indices = {src.index for src in dossier.sources}
    found = sorted({int(m.group(1)) for m in CITATION_PATTERN.finditer(analysis_text)})
    invalid = [idx for idx in found if idx not in valid_indices]
    warnings: List[str] = []

    if not dossier.sources:
        warnings.append("No external sources were retrieved; manual research is required.")
    if dossier.sources and not found:
        warnings.append("Analysis contains zero [Source N] citations.")
    if invalid:
        warnings.append(f"Analysis references non-existent source indices: {invalid}.")

    required_sections = [
        "## Executive Summary",
        "## Recent Strategic Developments",
        "## Preliminary Due Diligence Questions",
    ]
    for heading in required_sections:
        if heading not in analysis_text:
            warnings.append(f"Missing expected section heading: {heading}")

    passed = len(invalid) == 0 and (len(found) > 0 or not dossier.sources)
    return VerificationReport(
        passed=passed,
        cited_indices=found,
        invalid_citations=invalid,
        warnings=warnings,
    )
