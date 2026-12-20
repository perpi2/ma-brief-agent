from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from typing import Optional

from .models import CompanyDossier

DEFAULT_GEMINI_MODEL = os.environ.get("GEMINI_MODEL", "gemini-3.5-flash-lite")


def _format_sources_for_prompt(dossier: CompanyDossier) -> str:
    if not dossier.sources:
        return "No external sources were retrieved."
    lines = []
    for src in dossier.sources:
        date_part = f" ({src.published_at})" if src.published_at else ""
        lines.append(
            f"[Source {src.index}] ({src.source_type}{date_part}) {src.title}\n"
            f"URL: {src.url}\n"
            f"Excerpt: {src.snippet}"
        )
    return "\n\n".join(lines)


def _build_prompt(dossier: CompanyDossier) -> str:
    sources_block = _format_sources_for_prompt(dossier)
    ticker_info = f" ({dossier.ticker})" if dossier.ticker else ""
    sector_info = f" | Sector: {dossier.sector}" if dossier.sector else ""
    return (
        "You are an M&A and Corporate Strategy analyst at a global industrial technology leader "
        "(similar to Hexagon AB, listed on Nasdaq Stockholm) preparing a concise target screening brief "
        "for the executive leadership team.\n\n"
        f"Target Company: {dossier.company_name}{ticker_info}{sector_info}\n\n"
        "RULES:\n"
        "1. Rely ONLY on the numbered sources provided below. Never invent revenue, EBITDA, or valuation figures.\n"
        "2. Every factual claim MUST end with an explicit citation like [Source 1] or [Source 2].\n"
        "3. If a metric is missing from the sources, explicitly state 'Not available in retrieved sources'.\n"
        "4. Write crisp, executive-ready Markdown using these exact headings:\n"
        "   - ## Executive Summary\n"
        "   - ## Market Snapshot & Strategic Fit\n"
        "   - ## Recent Strategic Developments\n"
        "   - ## Preliminary Due Diligence Questions\n\n"
        f"RETRIEVED SOURCES:\n{sources_block}\n"
    )


def generate_llm_analysis(
    dossier: CompanyDossier,
    api_key: Optional[str] = None,
    model: str = DEFAULT_GEMINI_MODEL,
) -> str:
    """Call the Gemini REST API to synthesize a source-grounded M&A screening brief."""
    key = api_key or os.environ.get("GEMINI_API_KEY")
    if not key:
        raise ValueError("GEMINI_API_KEY is not set.")

    endpoint = (
        f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
    )
    payload = {
        "contents": [{"parts": [{"text": _build_prompt(dossier)}]}],
        "generationConfig": {"temperature": 0.2},
    }
    body = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        endpoint,
        data=body,
        headers={
            "Content-Type": "application/json",
            "x-goog-api-key": key,
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"Gemini API HTTP {exc.code}: {detail}") from exc

    candidates = data.get("candidates") or []
    if not candidates:
        raise RuntimeError("Gemini API returned no candidates.")
    parts = candidates[0].get("content", {}).get("parts") or []
    text = "".join(p.get("text", "") for p in parts).strip()
    if not text:
        raise RuntimeError("Gemini API returned empty text.")
    return text


def generate_deterministic_analysis(dossier: CompanyDossier) -> str:
    """Fallback structured brief generator when running without an LLM API key."""
    wiki_sources = [s for s in dossier.sources if s.source_type == "wikipedia"]
    market_sources = [s for s in dossier.sources if s.source_type == "market_data"]
    news_sources = [s for s in dossier.sources if s.source_type == "news"]

    if wiki_sources:
        w = wiki_sources[0]
        exec_summary = f"{w.snippet} [Source {w.index}]"
    else:
        exec_summary = "Company overview not available in retrieved sources."

    sector_text = dossier.sector or "industrial technology"
    if market_sources:
        m = market_sources[0]
        strategic_block = (
            f"- **Public Market Snapshot:** {m.snippet} [Source {m.index}]\n"
            f"- **Strategic Positioning:** Operates within **{sector_text}**; evaluate product adjacency, "
            "recurring software share, and Nordic/global customer overlap against internal Business Areas."
        )
    else:
        strategic_block = (
            "- **Public Market Snapshot:** Market data not available in retrieved sources.\n"
            f"- **Strategic Positioning:** Operates within **{sector_text}**; verify ownership and scale via primary filings."
        )

    if news_sources:
        news_bullets = "\n".join(
            f"- **{s.title}**"
            + (f" ({s.published_at})" if s.published_at else "")
            + f" [Source {s.index}]"
            for s in news_sources
        )
    else:
        news_bullets = "- No recent news articles retrieved."

    dd_questions = [
        f"- Validate {dossier.company_name}'s revenue split (hardware vs. recurring software/services) and EBITA margin from latest annual filings.",
        "- Assess product overlap, customer concentration, and M&A track record relative to existing Business Areas.",
        "- Confirm valuation multiples (EV/EBITA, EV/Sales) and balance sheet capacity from primary financial statements.",
    ]

    return (
        "## Executive Summary\n"
        f"{exec_summary}\n\n"
        "## Market Snapshot & Strategic Fit\n"
        f"{strategic_block}\n\n"
        "## Recent Strategic Developments\n"
        f"{news_bullets}\n\n"
        "## Preliminary Due Diligence Questions\n"
        + "\n".join(dd_questions)
    )


def analyze_dossier(dossier: CompanyDossier, use_llm: bool = True) -> tuple[str, str]:
    """Return (analysis_markdown, mode_label) using Gemini API if available, else deterministic fallback."""
    if use_llm and os.environ.get("GEMINI_API_KEY"):
        text = generate_llm_analysis(dossier)
        return text, f"gemini-api ({DEFAULT_GEMINI_MODEL})"
    return generate_deterministic_analysis(dossier), "deterministic-fallback"
