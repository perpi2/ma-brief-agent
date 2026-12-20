from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import List, Optional


@dataclass
class SourceItem:
    """A single verifiable external source fetched from an API."""

    index: int
    source_type: str  # e.g., "wikipedia", "news", "market_data", "report"
    title: str
    url: str
    snippet: str
    published_at: Optional[str] = None


@dataclass
class FinancialSnapshot:
    """Public market & fundamental snapshot fetched from Yahoo Finance."""

    ticker: str
    currency: str
    price: float
    return_1y_pct: Optional[float] = None
    week52_high: Optional[float] = None
    week52_low: Optional[float] = None
    exchange: Optional[str] = None
    market_cap: Optional[str] = None
    revenue: Optional[str] = None
    ebitda: Optional[str] = None
    ebitda_margin_pct: Optional[float] = None
    ev_to_ebitda: Optional[float] = None
    sparkline: List[float] = field(default_factory=list)
    sparkline_dates: List[str] = field(default_factory=list)


@dataclass
class CompanyDossier:
    """Raw structured intelligence gathered for a target company."""

    company_name: str
    ticker: Optional[str] = None
    sector: Optional[str] = None
    summary: str = ""
    financials: Optional[FinancialSnapshot] = None
    latest_report_title: Optional[str] = None
    latest_report_url: Optional[str] = None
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
