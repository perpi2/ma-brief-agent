from __future__ import annotations

import csv
import re
from pathlib import Path
from typing import Dict, List

from .models import CompanyDossier, VerificationReport


def slugify(name: str) -> str:
    slug = re.sub(r"[^a-zA-Z0-9]+", "_", name.strip().lower()).strip("_")
    return slug or "target"


def render_markdown_brief(
    dossier: CompanyDossier,
    analysis_markdown: str,
    verification: VerificationReport,
    mode_label: str,
) -> str:
    """Assemble the final executive-ready Markdown brief with sources and human review gate."""
    meta_parts = [f"**Generated:** {dossier.fetched_at}", f"**Engine:** `{mode_label}`"]
    if dossier.ticker:
        meta_parts.append(f"**Ticker:** `{dossier.ticker}`")
    if dossier.sector:
        meta_parts.append(f"**Sector:** {dossier.sector}")

    status_badge = "PASS" if verification.passed else "NEEDS REVIEW"
    warning_lines = (
        "\n".join(f"- Warning: {w}" for w in verification.warnings)
        if verification.warnings
        else "- All automated citation and structure checks passed."
    )

    if dossier.sources:
        source_lines = "\n".join(
            f"- **[Source {s.index}]** ({s.source_type}) [{s.title}]({s.url})"
            + (f" — *{s.published_at}*" if s.published_at else "")
            for s in dossier.sources
        )
    else:
        source_lines = "- No external sources retrieved."

    return (
        f"# M&A Target Screening Brief: {dossier.company_name}\n\n"
        + " | ".join(meta_parts)
        + "\n\n---\n\n"
        + f"{analysis_markdown.strip()}\n\n"
        + "---\n\n"
        + "## Source Verification & Human Review Gate\n"
        + f"- **Automated Verification Status:** `{status_badge}`\n"
        + f"- **Citations Used:** {verification.cited_indices or 'None'}\n"
        + f"{warning_lines}\n\n"
        + "### Mandatory Human Review Checklist (Before Executive / Board Distribution)\n"
        + "- [ ] Cross-check financial figures and ownership structure against primary filings (10-K / Annual Report).\n"
        + "- [ ] Confirm strategic overlap with relevant Business Area leaders.\n"
        + "- [ ] Verify that all linked sources are current and authoritative.\n\n"
        + "## Retrieved Sources\n"
        + f"{source_lines}\n"
    )


def write_brief(output_dir: Path, company_name: str, content: str) -> Path:
    output_dir.mkdir(parents=True, exist_ok=True)
    path = output_dir / f"{slugify(company_name)}_brief.md"
    path.write_text(content, encoding="utf-8")
    return path


def write_pipeline_summary_csv(output_dir: Path, rows: List[Dict[str, str]]) -> Path:
    output_dir.mkdir(parents=True, exist_ok=True)
    path = output_dir / "pipeline_summary.csv"
    fieldnames = [
        "company_name",
        "ticker",
        "sector",
        "sources_found",
        "citations_used",
        "verification_status",
        "engine",
        "brief_path",
    ]
    with path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)
    return path
