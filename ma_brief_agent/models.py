from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import List, Optional


@dataclass
class SourceItem:
    """A single verifiable external source fetched from an API."""

    index: int
    source_type: str  # e.g., "wikipedia", "news"
    title: str
    url: str
    snippet: str
    published_at: Optional[str] = None


@dataclass
class CompanyDossier:
    """Raw structured intelligence gathered for a target company."""

    company_name: str
    ticker: Optional[str] = None
    sector: Optional[str] = None
    summary: str = ""
    sources: List[SourceItem] = field(default_factory=list)
    fetched_at: str = field(
        default_factory=lambda: datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    )


@dataclass
class VerificationReport:
    """Result of automated citation and quality checks before human review."""

    passed: bool
    cited_indices: List[int]
    invalid_citations: List[int]
    warnings: List[str]
