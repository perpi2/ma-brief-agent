from __future__ import annotations

import csv
import json
import re
from pathlib import Path
from typing import Any, Dict, List, Optional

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
    if dossier.financials:
        f = dossier.financials
        ret = f" ({f.return_1y_pct:+.1f}% 1Y)" if f.return_1y_pct is not None else ""
        meta_parts.append(f"**Price:** {f.price} {f.currency}{ret}")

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
        + "- [ ] Cross-check financial figures and ownership structure against primary filings (Annual Report / Q-reports).\n"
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
        "price",
        "currency",
        "return_1y_pct",
        "sources_found",
        "citations_used",
        "verification_status",
        "engine",
        "brief_path",
    ]
    with path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)
    return path


def render_dashboard_html(
    payload: List[Dict[str, Any]],
    live_app: bool = False,
    gemini_active: bool = False,
) -> str:
    """Render the interactive dashboard HTML from prepared pipeline records."""
    data_json = json.dumps(payload, ensure_ascii=False)
    html = _DASHBOARD_TEMPLATE.replace("__PIPELINE_DATA__", data_json)
    html = html.replace("__IS_LIVE_APP__", "true" if live_app else "false")
    html = html.replace("__GEMINI_ACTIVE__", "true" if gemini_active else "false")
    return html


def write_html_dashboard(
    output_dir: Path,
    rows: List[Dict[str, str]],
    briefs_by_company: Optional[Dict[str, str]] = None,
    extras_by_company: Optional[Dict[str, Dict[str, Any]]] = None,
) -> Path:
    """Generate a self-contained interactive executive HTML dashboard for the M&A pipeline."""
    output_dir.mkdir(parents=True, exist_ok=True)
    path = output_dir / "dashboard.html"
    payload = []
    briefs = briefs_by_company or {}
    extras = extras_by_company or {}
    for row in rows:
        name = row.get("company_name", "")
        item: Dict[str, Any] = dict(row)
        item["sources_found"] = int(row.get("sources_found") or 0)
        item["citations_used"] = int(row.get("citations_used") or 0)
        item["brief_markdown"] = briefs.get(name, "")
        extra = extras.get(name, {})
        item["week52_high"] = extra.get("week52_high")
        item["week52_low"] = extra.get("week52_low")
        item["exchange"] = extra.get("exchange")
        item["market_cap"] = extra.get("market_cap")
        item["revenue"] = extra.get("revenue")
        item["ebitda"] = extra.get("ebitda")
        item["ebitda_margin_pct"] = extra.get("ebitda_margin_pct")
        item["ev_to_ebitda"] = extra.get("ev_to_ebitda")
        item["sparkline"] = extra.get("sparkline") or []
        item["sparkline_dates"] = extra.get("sparkline_dates") or []
        item["latest_report_title"] = extra.get("latest_report_title")
        item["latest_report_url"] = extra.get("latest_report_url")
        item["review"] = extra.get("review") or {}
        item["dd_document"] = extra.get("dd_document")
        item["dd_documents"] = extra.get("dd_documents") or []
        item["dd_history"] = extra.get("dd_history") or []
        payload.append(item)

    html = render_dashboard_html(payload, live_app=False, gemini_active=False)
    path.write_text(html, encoding="utf-8")
    return path


_DASHBOARD_TEMPLATE = r"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>M&amp;A Target Screening Dashboard</title>
  <style>
    :root {
      --bg: #F8FAFC;
      --card: #FFFFFF;
      --surface-container: #F1F5F9;
      --navy: #0F2537;
      --navy-soft: #1D3245;
      --accent: #0F2537;
      --primary-container: #E8F2FF;
      --pass: #065F46;
      --pass-accent: #059669;
      --pass-bg: #ECFDF5;
      --warn: #92400E;
      --warn-accent: #D97706;
      --warn-bg: #FFFBEB;
      --review: #991B1B;
      --review-accent: #DC2626;
      --review-bg: #FEF2F2;
      --text: #0F172A;
      --muted: #64748B;
      --border: #E2E8F0;
      --outline: #CBD5E1;
      --mono: "JetBrains Mono", ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
    }
    * { box-sizing: border-box; margin: 0; padding: 0; }
    body {
      font-family: "Inter", -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
      background: var(--bg);
      color: var(--text);
      line-height: 1.55;
      -webkit-font-smoothing: antialiased;
    }
    header {
      position: sticky;
      top: 0;
      z-index: 30;
      background: #FFFFFF;
      color: var(--text);
      padding: 16px 32px;
      display: flex;
      justify-content: space-between;
      align-items: center;
      flex-wrap: wrap;
      gap: 12px;
      border-bottom: 1px solid var(--border);
      box-shadow: none;
    }
    header h1 { font-size: 18px; font-weight: 600; letter-spacing: -0.015em; color: var(--navy); }
    header p { font-size: 12.5px; color: var(--muted); margin-top: 2px; }
    .badge-header {
      background: var(--surface-container);
      border: 1px solid var(--border);
      padding: 5px 12px;
      border-radius: 6px;
      font-size: 12px;
      font-family: var(--mono);
      color: var(--navy);
      font-weight: 500;
    }
    main { max-width: 1320px; margin: 24px auto; padding: 0 24px 56px; }
    .controls {
      display: flex;
      gap: 12px;
      flex-wrap: wrap;
      align-items: center;
      margin-bottom: 20px;
    }
    .btn-group { display: flex; gap: 6px; }
    .filter-btn {
      border: 1px solid var(--border);
      background: var(--card);
      color: var(--text);
      padding: 7px 14px;
      border-radius: 6px;
      font-size: 13px;
      font-weight: 500;
      cursor: pointer;
      transition: all 0.12s ease-out;
    }
    .filter-btn:hover { border-color: var(--navy); color: var(--navy); background: var(--surface-container); }
    .filter-btn.active { background: var(--navy); color: #FFFFFF; border-color: var(--navy); }
    select {
      border: 1px solid var(--border);
      background: var(--card);
      color: var(--text);
      padding: 7px 12px;
      border-radius: 6px;
      font-size: 13px;
      min-width: 260px;
    }
    select:focus { outline: none; border-color: var(--navy); }
    .kpis {
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(220px, 1fr));
      gap: 16px;
      margin-bottom: 20px;
    }
    .kpi-card {
      background: var(--card);
      border: 1px solid var(--border);
      border-radius: 8px;
      padding: 18px 20px;
      box-shadow: none;
    }
    .kpi-label { font-size: 11px; text-transform: uppercase; letter-spacing: 0.05em; color: var(--muted); font-weight: 600; }
    .kpi-value {
      font-size: 28px;
      font-weight: 600;
      letter-spacing: -0.02em;
      margin-top: 6px;
      color: var(--navy);
      font-variant-numeric: tabular-nums lining-nums;
    }
    .kpi-sub { font-size: 12.5px; color: var(--muted); margin-top: 4px; }
    .grid-2 {
      display: grid;
      grid-template-columns: 1fr 1.65fr;
      gap: 16px;
      margin-bottom: 20px;
    }
    @media (max-width: 920px) { .grid-2 { grid-template-columns: 1fr; } }
    .card {
      background: var(--card);
      border: 1px solid var(--border);
      border-radius: 8px;
      padding: 20px 22px;
      box-shadow: none;
    }
    .card h2 { font-size: 15px; font-weight: 600; letter-spacing: -0.01em; margin-bottom: 14px; color: var(--navy); }
    .donut-wrap { display: flex; align-items: center; gap: 24px; justify-content: center; padding: 10px 0; }
    .donut {
      width: 152px;
      height: 152px;
      border-radius: 50%;
      display: flex;
      align-items: center;
      justify-content: center;
    }
    .donut-hole {
      width: 96px;
      height: 96px;
      border-radius: 50%;
      background: var(--card);
      display: flex;
      flex-direction: column;
      align-items: center;
      justify-content: center;
      font-weight: 600;
      font-size: 21px;
      color: var(--navy);
      font-variant-numeric: tabular-nums lining-nums;
    }
    .donut-hole span { font-size: 11px; font-weight: 600; color: var(--muted); letter-spacing: 0.04em; }
    .legend { display: flex; flex-direction: column; gap: 10px; font-size: 13px; }
    .legend-item { display: flex; align-items: center; gap: 8px; }
    .dot { width: 10px; height: 10px; border-radius: 50%; }
    .bar-row { margin-bottom: 13px; }
    .bar-header { display: flex; justify-content: space-between; font-size: 13px; margin-bottom: 4px; font-variant-numeric: tabular-nums lining-nums; }
    .bar-track { background: var(--surface-container); border-radius: 4px; height: 8px; overflow: hidden; margin-bottom: 3px; }
    .bar-fill-src { background: #94A3B8; height: 100%; border-radius: 4px; }
    .bar-fill-cit { background: var(--navy); height: 100%; border-radius: 4px; }
    .bar-legend { display: flex; gap: 16px; font-size: 12px; color: var(--muted); margin-bottom: 12px; }
    table { width: 100%; border-collapse: collapse; font-size: 13px; }
    th {
      text-align: left;
      padding: 10px 12px;
      border-bottom: 1px solid var(--outline);
      color: var(--muted);
      font-size: 11px;
      font-weight: 600;
      text-transform: uppercase;
      letter-spacing: 0.04em;
      background: var(--bg);
    }
    td {
      padding: 12px;
      border-bottom: 1px solid var(--border);
      font-variant-numeric: tabular-nums lining-nums;
    }
    tbody tr { cursor: pointer; transition: background 0.12s ease-out; }
    tbody tr:hover { background: var(--bg); }
    .pill {
      display: inline-block;
      padding: 3px 9px;
      border-radius: 999px;
      font-size: 11px;
      font-weight: 600;
      letter-spacing: 0.02em;
    }
    .pill-pass { background: var(--pass-bg); color: var(--pass); }
    .pill-review { background: var(--review-bg); color: var(--review); }
    .ret-pos { color: var(--pass); font-weight: 600; }
    .ret-neg { color: var(--review); font-weight: 600; }
    .drawer-backdrop {
      position: fixed;
      inset: 0;
      background: rgba(15, 37, 55, 0.42);
      display: none;
      justify-content: flex-end;
      z-index: 50;
    }
    .drawer-backdrop.open { display: flex; }
    .drawer {
      background: var(--bg);
      width: min(860px, 95vw);
      height: 100%;
      padding: 24px 28px;
      overflow-y: auto;
      border-left: 1px solid var(--border);
      box-shadow: none;
    }
    .drawer-top {
      display: flex;
      justify-content: space-between;
      align-items: flex-start;
      background: var(--card);
      border: 1px solid var(--border);
      border-radius: 8px;
      padding: 16px 20px;
      margin-bottom: 16px;
    }
    .close-btn {
      background: var(--card);
      border: 1px solid var(--outline);
      color: var(--text);
      border-radius: 6px;
      padding: 6px 12px;
      cursor: pointer;
      font-size: 13px;
      font-weight: 500;
    }
    .close-btn:hover { background: var(--surface-container); border-color: var(--navy); }
    .metrics-strip {
      display: grid;
      grid-template-columns: repeat(3, 1fr);
      gap: 10px;
      margin-bottom: 14px;
    }
    .metric-box {
      background: var(--card);
      border: 1px solid var(--border);
      border-radius: 8px;
      padding: 12px 14px;
    }
    .metric-box .mlabel { font-size: 10.5px; text-transform: uppercase; color: var(--muted); font-weight: 600; letter-spacing: 0.04em; }
    .metric-box .mval {
      font-size: 16px;
      font-weight: 600;
      color: var(--navy);
      margin-top: 3px;
      font-variant-numeric: tabular-nums lining-nums;
    }
    .report-links {
      display: flex;
      gap: 8px;
      flex-wrap: wrap;
      margin-bottom: 16px;
    }
    .report-btn {
      display: inline-flex;
      align-items: center;
      gap: 6px;
      padding: 7px 13px;
      border-radius: 6px;
      font-size: 12.5px;
      font-weight: 500;
      text-decoration: none;
      background: var(--primary-container);
      color: var(--navy);
      border: 1px solid #BFDBFE;
      transition: background 0.12s ease-out, border-color 0.12s ease-out;
    }
    .report-btn:hover { background: #DBEAFE; border-color: var(--navy); }
    .sugg-market {
      display: inline-block;
      background: var(--surface-container);
      color: var(--muted);
      border: 1px solid var(--border);
      padding: 1px 6px;
      border-radius: 4px;
      font-size: 11px;
      font-weight: 600;
      font-family: var(--mono);
      margin-right: 6px;
    }
    .spark-card {
      background: var(--card);
      border: 1px solid var(--border);
      border-radius: 8px;
      padding: 14px 16px;
      margin-bottom: 16px;
    }
    .spark-header { display: flex; justify-content: space-between; font-size: 12px; color: var(--muted); margin-bottom: 6px; }
    .brief-body {
      font-size: 14px;
      color: var(--text);
      line-height: 1.65;
      background: var(--card);
      border: 1px solid var(--border);
      border-radius: 8px;
      padding: 16px 20px;
    }
    .brief-body h2 {
      font-size: 14.5px;
      font-weight: 600;
      color: var(--navy);
      margin: 18px 0 8px;
      padding-bottom: 6px;
      border-bottom: 1px solid var(--border);
    }
    .brief-body h2:first-child { margin-top: 0; }
    .brief-body h3 { font-size: 13.5px; font-weight: 600; color: var(--navy); margin: 14px 0 6px; }
    .brief-body p { margin-bottom: 10px; }
    .brief-body ul { margin: 6px 0 12px 20px; }
    .brief-body li { margin-bottom: 6px; }
    .brief-body a { color: var(--navy); text-decoration: underline; text-decoration-color: var(--outline); font-weight: 500; }
    .brief-body a:hover { text-decoration-color: var(--navy); }
    .src-badge {
      display: inline-block;
      background: var(--primary-container);
      color: var(--navy);
      font-family: var(--mono);
      font-size: 11px;
      font-weight: 500;
      padding: 1px 6px;
      border-radius: 4px;
      margin-left: 2px;
    }
    .checklist {
      margin-top: 16px;
      padding: 16px 18px;
      border: 1px solid var(--border);
      border-radius: 8px;
      background: var(--card);
    }
    .checklist-header {
      display: flex;
      justify-content: space-between;
      align-items: center;
      gap: 10px;
      margin-bottom: 10px;
    }
    .review-progress-track {
      width: 100%;
      height: 6px;
      background: var(--surface-container);
      border-radius: 999px;
      overflow: hidden;
      margin-bottom: 14px;
    }
    .review-progress-fill {
      height: 100%;
      width: 0%;
      background: var(--navy);
      border-radius: 999px;
      transition: width 0.2s, background 0.2s;
    }
    .review-progress-fill.done { background: var(--pass-accent); }
    .review-item {
      background: var(--bg);
      border: 1px solid var(--border);
      border-radius: 6px;
      padding: 10px 12px;
      margin-bottom: 10px;
      transition: border-color 0.12s ease-out;
    }
    .review-item.checked { border-color: #A7F3D0; background: var(--pass-bg); }
    .review-item label {
      display: flex;
      gap: 9px;
      align-items: flex-start;
      font-size: 13px;
      font-weight: 500;
      cursor: pointer;
      color: var(--navy);
    }
    .review-fields {
      display: grid;
      grid-template-columns: 1.4fr 1fr;
      gap: 8px;
      margin-top: 8px;
      padding-left: 22px;
    }
    @media (max-width: 600px) { .review-fields { grid-template-columns: 1fr; } }
    .review-input {
      width: 100%;
      padding: 6px 9px;
      border: 1px solid var(--border);
      border-radius: 6px;
      font-size: 12px;
      background: #FFFFFF;
      color: var(--text);
    }
    .review-input:focus { outline: none; border-color: var(--navy); }
    .review-link-wrap { display: flex; gap: 6px; align-items: center; }
    .review-open-link {
      font-size: 11.5px;
      font-weight: 500;
      color: var(--navy);
      text-decoration: none;
      white-space: nowrap;
      padding: 4px 8px;
      background: var(--primary-container);
      border-radius: 4px;
    }
    .review-open-link:hover { background: #DBEAFE; }
    .review-footer {
      display: flex;
      gap: 10px;
      align-items: center;
      justify-content: space-between;
      flex-wrap: wrap;
      margin-top: 12px;
      padding-top: 12px;
      border-top: 1px solid var(--border);
    }
    .review-pill-pending { background: var(--surface-container); color: var(--muted); }
    .review-pill-progress { background: var(--warn-bg); color: var(--warn); }
    .review-pill-approved { background: var(--pass-bg); color: var(--pass); }
    .pptx-btn {
      background: var(--navy) !important;
      color: #FFFFFF !important;
      border-color: var(--navy) !important;
      cursor: pointer;
      font-family: inherit;
    }
    .pptx-btn:hover { background: var(--navy-soft) !important; border-color: var(--navy-soft) !important; }
    .pptx-btn:disabled { opacity: 0.65; cursor: wait; }
    .pptx-status {
      width: 100%;
      font-size: 12px;
      margin-top: -6px;
      margin-bottom: 12px;
      display: none;
    }
    .page-badge {
      display: inline-block;
      background: var(--primary-container);
      color: var(--navy);
      font-family: var(--mono);
      font-size: 11px;
      font-weight: 500;
      padding: 1px 6px;
      border-radius: 4px;
      margin-left: 2px;
    }
    .dd-card {
      margin-top: 16px;
      padding: 16px 18px;
      border: 1px solid var(--border);
      border-radius: 8px;
      background: var(--card);
    }
    .dd-header {
      display: flex;
      justify-content: space-between;
      align-items: center;
      gap: 10px;
      flex-wrap: wrap;
      margin-bottom: 12px;
    }
    .dd-upload-row {
      display: flex;
      gap: 10px;
      align-items: center;
      flex-wrap: wrap;
      margin-bottom: 12px;
    }
    .dd-file-label {
      display: inline-flex;
      align-items: center;
      gap: 6px;
      padding: 7px 13px;
      border-radius: 6px;
      background: var(--bg);
      border: 1px dashed var(--outline);
      color: var(--navy);
      font-size: 12.5px;
      font-weight: 500;
      cursor: pointer;
      transition: background 0.12s ease-out, border-color 0.12s ease-out;
    }
    .dd-file-label:hover { background: var(--primary-container); border-color: var(--navy); }
    .dd-chips {
      display: flex;
      gap: 6px;
      flex-wrap: wrap;
      margin-bottom: 10px;
    }
    .dd-chip {
      border: 1px solid var(--border);
      background: var(--bg);
      color: var(--text);
      padding: 5px 10px;
      border-radius: 999px;
      font-size: 11.5px;
      cursor: pointer;
      transition: all 0.12s ease-out;
    }
    .dd-chip:hover { border-color: var(--navy); color: var(--navy); background: var(--primary-container); }
    .dd-ask-row {
      display: flex;
      gap: 8px;
      margin-bottom: 10px;
    }
    .dd-answer-box {
      display: none;
      background: var(--bg);
      border: 1px solid var(--border);
      border-radius: 8px;
      padding: 13px 15px;
      margin-top: 10px;
    }
    .dd-answer-box .brief-body {
      background: transparent;
      border: none;
      padding: 0;
    }
    .dd-answer-meta {
      display: flex;
      justify-content: space-between;
      align-items: center;
      gap: 8px;
      flex-wrap: wrap;
      margin-bottom: 8px;
      font-size: 11.5px;
      color: var(--muted);
    }
    .dd-excerpts {
      margin-top: 10px;
      border-top: 1px solid var(--border);
      padding-top: 8px;
      font-size: 12px;
      color: var(--muted);
    }
    .dd-excerpts summary { cursor: pointer; font-weight: 600; color: var(--text); }
    .dd-excerpt-item {
      background: var(--card);
      border: 1px solid var(--border);
      border-radius: 6px;
      padding: 8px 10px;
      margin-top: 6px;
      white-space: pre-wrap;
      line-height: 1.45;
      color: var(--text);
    }
    .dd-docs-list {
      display: flex;
      flex-direction: column;
      gap: 6px;
      margin-bottom: 12px;
    }
    .dd-doc-item {
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 8px;
      background: var(--bg);
      border: 1px solid var(--border);
      border-radius: 6px;
      padding: 7px 11px;
      font-size: 12.5px;
    }
    .dd-doc-info {
      display: flex;
      align-items: center;
      gap: 7px;
      flex-wrap: wrap;
      min-width: 0;
    }
    .dd-type-tag {
      background: var(--primary-container);
      color: var(--navy);
      font-family: var(--mono);
      font-size: 10.5px;
      font-weight: 500;
      padding: 2px 7px;
      border-radius: 4px;
      white-space: nowrap;
    }
    .dd-type-tag.quarterly { background: var(--warn-bg); color: var(--warn); }
    .dd-doc-actions {
      display: flex;
      align-items: center;
      gap: 6px;
      flex-shrink: 0;
    }
    .dd-scope-bar {
      display: flex;
      align-items: center;
      gap: 8px;
      flex-wrap: wrap;
      margin-bottom: 10px;
      font-size: 12px;
      color: var(--muted);
    }
    .dd-scope-select {
      padding: 6px 10px;
      border-radius: 6px;
      border: 1px solid var(--outline);
      background: #FFFFFF;
      font-size: 12.5px;
      color: var(--navy);
      min-width: 210px;
    }
    .dd-chip-compare {
      border-color: #BFDBFE;
      background: var(--primary-container);
      color: var(--navy);
      font-weight: 500;
    }
    .dd-doc-legend {
      display: flex;
      gap: 6px;
      flex-wrap: wrap;
      margin-bottom: 8px;
    }
    .dd-legend-pill {
      background: var(--surface-container);
      color: var(--text);
      border: 1px solid var(--border);
      border-radius: 4px;
      padding: 2px 8px;
      font-size: 11px;
      font-family: var(--mono);
    }
    .dd-history {
      margin-top: 12px;
      padding-top: 10px;
      border-top: 1px dashed var(--outline);
    }
    .dd-history-list {
      display: flex;
      flex-direction: column;
      gap: 5px;
      margin-top: 6px;
    }
    .dd-history-btn {
      text-align: left;
      background: var(--bg);
      border: 1px solid var(--border);
      border-radius: 6px;
      padding: 6px 10px;
      font-size: 12px;
      color: var(--text);
      cursor: pointer;
      display: flex;
      justify-content: space-between;
      gap: 8px;
    }
    .dd-history-btn:hover { border-color: var(--navy); background: var(--primary-container); }
    .add-bar {
      background: var(--card);
      border: 1px solid var(--border);
      border-radius: 8px;
      padding: 14px 18px;
      margin-bottom: 20px;
      display: flex;
      gap: 10px;
      align-items: center;
      flex-wrap: wrap;
      box-shadow: none;
    }
    .search-wrap {
      position: relative;
      flex: 1;
      min-width: 280px;
    }
    .search-input {
      width: 100%;
      padding: 9px 13px;
      border: 1px solid var(--border);
      border-radius: 6px;
      background: var(--bg);
      color: var(--text);
      font-size: 13.5px;
      outline: none;
      transition: border-color 0.12s ease-out, background 0.12s ease-out;
    }
    .search-input:focus { border-color: var(--navy); background: #FFFFFF; }
    .suggestions {
      position: absolute;
      top: calc(100% + 4px);
      left: 0;
      right: 0;
      background: #FFFFFF;
      border: 1px solid var(--outline);
      border-radius: 6px;
      box-shadow: 0 4px 12px rgba(15, 23, 42, 0.08);
      z-index: 40;
      max-height: 310px;
      overflow-y: auto;
      display: none;
    }
    .suggestions.open { display: block; }
    .sugg-item {
      padding: 10px 14px;
      cursor: pointer;
      display: flex;
      justify-content: space-between;
      align-items: center;
      border-bottom: 1px solid var(--surface-container);
      gap: 10px;
    }
    .sugg-item:last-child { border-bottom: none; }
    .sugg-item:hover { background: var(--bg); }
    .sugg-name { font-weight: 600; font-size: 13.5px; color: var(--navy); }
    .sugg-sub { font-size: 11.5px; color: var(--muted); }
    .sugg-ticker {
      background: var(--primary-container);
      color: var(--navy);
      padding: 2px 8px;
      border-radius: 4px;
      font-size: 11.5px;
      font-weight: 500;
      font-family: var(--mono);
      white-space: nowrap;
    }
    .primary-btn {
      background: var(--navy);
      color: #FFFFFF;
      border: 1px solid var(--navy);
      padding: 9px 16px;
      border-radius: 6px;
      font-size: 13px;
      font-weight: 500;
      cursor: pointer;
      white-space: nowrap;
      transition: background 0.12s ease-out;
    }
    .primary-btn:hover { background: var(--navy-soft); border-color: var(--navy-soft); }
    .primary-btn:disabled { opacity: 0.6; cursor: wait; }
    .secondary-btn {
      background: #FFFFFF;
      color: var(--navy);
      border: 1px solid var(--border);
      padding: 9px 14px;
      border-radius: 6px;
      font-size: 13px;
      font-weight: 500;
      cursor: pointer;
      white-space: nowrap;
    }
    .secondary-btn:hover { border-color: var(--navy); background: var(--surface-container); }
    .status-toast {
      font-size: 12.5px;
      color: var(--navy);
      font-weight: 500;
      width: 100%;
      display: none;
    }
    .remove-btn {
      background: none;
      border: none;
      color: #94A3B8;
      font-size: 16px;
      cursor: pointer;
      padding: 2px 6px;
      border-radius: 4px;
    }
    .remove-btn:hover { background: var(--review-bg); color: var(--review); }
  </style>
</head>
<body>
  <header>
    <div>
      <h1>M&amp;A Target Screening &amp; Intelligence Dashboard</h1>
      <p>Live Market Metrics &bull; Automated API Collection &bull; Source-Grounded Synthesis &bull; Citation Verification</p>
    </div>
    <div class="badge-header" id="headerBadge">ma-brief-agent &bull; Executive View</div>
  </header>

  <main>
    <div class="add-bar" id="liveAddBar" style="display:none;">
      <div class="search-wrap">
        <input
          type="text"
          id="companySearch"
          class="search-input"
          placeholder="Add company by name or ticker (e.g. Saab, VOLV-B.ST, Atlas Copco, Mycronic)..."
          autocomplete="off"
        />
        <div class="suggestions" id="suggestionsBox"></div>
      </div>
      <button class="primary-btn" id="addManualBtn">+ Screen Target</button>
      <button class="secondary-btn" id="refreshAllBtn">Refresh All</button>
      <div class="status-toast" id="statusToast"></div>
    </div>
    <div class="controls">
      <div class="btn-group" id="statusFilters">
        <button class="filter-btn active" data-status="ALL">All Statuses</button>
        <button class="filter-btn" data-status="PASS">Verified (PASS)</button>
        <button class="filter-btn" data-status="NEEDS_REVIEW">Needs Review</button>
      </div>
      <select id="sectorFilter">
        <option value="ALL">All Sectors</option>
      </select>
    </div>

    <div class="kpis">
      <div class="kpi-card">
        <div class="kpi-label">Targets Screened</div>
        <div class="kpi-value" id="kpiTotal">0</div>
        <div class="kpi-sub">Public &amp; private companies in view</div>
      </div>
      <div class="kpi-card">
        <div class="kpi-label">Verified Ready (PASS)</div>
        <div class="kpi-value" id="kpiPass" style="color: var(--pass);">0</div>
        <div class="kpi-sub" id="kpiPassPct">0% passed citation verification</div>
      </div>
      <div class="kpi-card">
        <div class="kpi-label">Avg. 1Y Share Return</div>
        <div class="kpi-value" id="kpiAvgRet">—</div>
        <div class="kpi-sub">Across targets with live market data</div>
      </div>
      <div class="kpi-card">
        <div class="kpi-label">Avg. Sources / Target</div>
        <div class="kpi-value" id="kpiAvgSources">0.0</div>
        <div class="kpi-sub">Market, Wikipedia &amp; news sources</div>
      </div>
    </div>

    <div class="grid-2">
      <div class="card">
        <h2>Quality Gate Status</h2>
        <div class="donut-wrap">
          <div class="donut" id="donutChart">
            <div class="donut-hole"><div id="donutPct">0%</div><span>PASS</span></div>
          </div>
          <div class="legend" id="donutLegend"></div>
        </div>
      </div>

      <div class="card">
        <h2>Sources vs. Citations by Target</h2>
        <div class="bar-legend">
          <span><span class="dot" style="display:inline-block;background:#94A3B8;margin-right:5px;"></span>Sources Found</span>
          <span><span class="dot" style="display:inline-block;background:#0F2537;margin-right:5px;"></span>Citations Used</span>
        </div>
        <div id="barChart"></div>
      </div>
    </div>

    <div class="card">
      <h2>M&amp;A Pipeline Overview <span style="font-weight:400;font-size:12px;color:var(--muted);">(Click any company for formatted brief, chart &amp; review checklist)</span></h2>
      <table>
        <thead>
          <tr>
            <th>Company</th>
            <th>Ticker</th>
            <th>Sector</th>
            <th>Price</th>
            <th>1Y Return</th>
            <th>Status</th>
            <th>Review</th>
            <th>Sources</th>
            <th>Engine</th>
            <th id="removeColHeader" style="display:none;width:36px;"></th>
          </tr>
        </thead>
        <tbody id="tableBody"></tbody>
      </table>
    </div>
  </main>

  <div class="drawer-backdrop" id="drawerBackdrop">
    <div class="drawer">
      <div class="drawer-top">
        <div>
          <h2 id="drawerTitle" style="font-size:20px;color:var(--navy);"></h2>
          <p id="drawerMeta" style="font-size:12px;color:var(--muted);margin-top:3px;"></p>
        </div>
        <button class="close-btn" id="closeDrawer">Close</button>
      </div>
      <div id="drawerMetrics"></div>
      <div id="drawerLinks"></div>
      <div id="pptxStatus" class="pptx-status"></div>
      <div id="drawerSparkline"></div>
      <div class="brief-body" id="drawerBrief"></div>
      <div class="dd-card" id="ddCard" style="display:none;">
        <div class="dd-header">
          <h3 style="font-size:14.5px;color:var(--navy);">Annual &amp; Quarterly Report Due Diligence (Multi-PDF Q&amp;A)</h3>
          <span class="pill review-pill-pending" id="ddDocBadge">No PDFs saved</span>
        </div>
        <div class="dd-upload-row">
          <select id="ddReportTypeSelect" class="dd-scope-select" style="min-width:155px;">
            <option value="auto">Auto-detect type</option>
            <option value="Annual Report">Annual Report</option>
            <option value="Quarterly Report">Quarterly Report (Q1–Q4)</option>
            <option value="Financial Report">Other Filing</option>
          </select>
          <label class="dd-file-label" for="ddPdfInput">📄 Add Report PDF</label>
          <input type="file" id="ddPdfInput" accept="application/pdf" style="display:none;" />
          <span id="ddUploadStatus" style="font-size:12px;color:var(--muted);"></span>
        </div>
        <div id="ddDocsList" class="dd-docs-list"></div>
        <div id="ddScopeBar" class="dd-scope-bar" style="display:none;">
          <label for="ddScopeSelect"><strong>Query scope:</strong></label>
          <select id="ddScopeSelect" class="dd-scope-select"></select>
        </div>
        <div class="dd-chips" id="ddQuickChips">
          <button type="button" class="dd-chip dd-chip-compare" id="ddCompareChip" style="display:none;" data-compare="1" data-q="Jämför rapporterna och sammanfatta det viktigaste som hänt från den äldre rapporten fram till den senaste gällande omsättning, lönsamhet, risker och utsikter.">🔄 Compare reports: what changed up to latest?</button>
          <button type="button" class="dd-chip" data-q="What share of revenue is recurring or software/SaaS? Cite exact figures and pages.">Recurring / software revenue split?</button>
          <button type="button" class="dd-chip" data-q="What are the key risks and customer concentration mentioned in the report?">Key risks &amp; customer concentration?</button>
          <button type="button" class="dd-chip" data-q="Summarize recent acquisitions, M&amp;A activity, and capital allocation.">Recent M&amp;A &amp; capital allocation?</button>
          <button type="button" class="dd-chip" data-q="What are the profitability drivers, margins, and financial targets?">Profitability drivers &amp; financial targets?</button>
        </div>
        <div class="dd-ask-row">
          <input type="text" id="ddQuestionInput" class="review-input" style="font-size:13px;padding:8px 11px;" placeholder="Ask a question in Swedish or English (e.g. Vad har ändrats mellan årsrapporten och Q3?)..." />
          <button type="button" class="primary-btn" id="ddAskBtn" style="padding:8px 14px;font-size:12.5px;">Ask PDF</button>
        </div>
        <div class="dd-answer-box" id="ddAnswerBox">
          <div class="dd-answer-meta">
            <span id="ddVerifyPill" class="pill review-pill-pending"></span>
            <span id="ddEngineMeta"></span>
          </div>
          <div id="ddDocLegend" class="dd-doc-legend" style="display:none;"></div>
          <div class="brief-body" id="ddAnswerBody" style="font-size:13px;"></div>
          <details class="dd-excerpts" id="ddExcerptsDetails" style="display:none;">
            <summary>View retrieved PDF source page excerpts</summary>
            <div id="ddExcerptsList"></div>
          </details>
        </div>
        <div class="dd-history" id="ddHistoryBox" style="display:none;">
          <div style="font-size:11.5px;font-weight:600;color:var(--muted);text-transform:uppercase;letter-spacing:0.4px;">Saved Q&amp;A History</div>
          <div id="ddHistoryList" class="dd-history-list"></div>
        </div>
      </div>
      <div class="checklist" id="reviewBox">
        <div class="checklist-header">
          <h3 style="font-size:14.5px;color:var(--navy);">Mandatory Human Review Checklist</h3>
          <span class="pill review-pill-pending" id="reviewBadge">0 / 3 Pending</span>
        </div>
        <div class="review-progress-track">
          <div class="review-progress-fill" id="reviewProgressFill"></div>
        </div>
        <div id="reviewItemsContainer"></div>
        <div class="review-footer">
          <input type="text" id="reviewerNameInput" class="review-input" style="max-width:220px;" placeholder="Reviewer name (e.g. Per Ihse)" />
          <div style="display:flex;align-items:center;gap:10px;">
            <span id="reviewSaveStatus" style="font-size:12px;color:var(--muted);"></span>
            <button class="primary-btn" id="saveReviewBtn" style="padding:7px 14px;font-size:12.5px;">Save Review</button>
          </div>
        </div>
      </div>
    </div>
  </div>

  <script>
    let DATA = __PIPELINE_DATA__;
    const IS_LIVE_APP = __IS_LIVE_APP__;
    const GEMINI_ACTIVE = __GEMINI_ACTIVE__;
    let activeStatus = "ALL";
    let activeSector = "ALL";

    if (IS_LIVE_APP) {
      document.getElementById("liveAddBar").style.display = "flex";
      document.getElementById("removeColHeader").style.display = "table-cell";
      document.getElementById("headerBadge").textContent = GEMINI_ACTIVE
        ? "Live App • Gemini AI Active"
        : "Live App • Deterministic Mode (add GEMINI_API_KEY in .env)";
    }

    const sectorSelect = document.getElementById("sectorFilter");
    function rebuildSectorDropdown() {
      const current = sectorSelect.value;
      sectorSelect.innerHTML = '<option value="ALL">All Sectors</option>';
      [...new Set(DATA.map(d => d.sector).filter(Boolean))].sort().forEach(sec => {
        const opt = document.createElement("option");
        opt.value = sec;
        opt.textContent = sec;
        sectorSelect.appendChild(opt);
      });
      if ([...sectorSelect.options].some(o => o.value === current)) {
        sectorSelect.value = current;
      } else {
        activeSector = "ALL";
      }
    }
    rebuildSectorDropdown();

    // ==================== LIVE AUTOCOMPLETE & ADD ====================
    const searchInput = document.getElementById("companySearch");
    const suggBox = document.getElementById("suggestionsBox");
    const toast = document.getElementById("statusToast");
    const addBtn = document.getElementById("addManualBtn");
    const refreshBtn = document.getElementById("refreshAllBtn");
    let searchTimer = null;
    let lastSuggestions = [];

    function showToast(msg, isErr = false) {
      toast.style.display = "block";
      toast.style.color = isErr ? "#b91c1c" : "#0284c7";
      toast.textContent = msg;
    }

    async function fetchSuggestions(q) {
      if (!IS_LIVE_APP) return;
      try {
        const resp = await fetch(`/api/search?q=${encodeURIComponent(q)}`);
        const json = await resp.json();
        lastSuggestions = json.results || [];
        renderSuggestions(lastSuggestions);
      } catch (e) {
        suggBox.classList.remove("open");
      }
    }

    function renderSuggestions(list) {
      if (!list.length) {
        suggBox.classList.remove("open");
        return;
      }
      suggBox.innerHTML = "";
      list.forEach(item => {
        const div = document.createElement("div");
        div.className = "sugg-item";
        div.innerHTML = `
          <div>
            <div class="sugg-name">${escapeHtml(item.company)}</div>
            <div class="sugg-sub"><span class="sugg-market">${escapeHtml(item.exchange || "Public Exchange")}</span>${escapeHtml(item.sector || "Public Equity")}</div>
          </div>
          <span class="sugg-ticker">${escapeHtml(item.ticker)}</span>
        `;
        div.addEventListener("click", () => {
          suggBox.classList.remove("open");
          searchInput.value = "";
          addCompany(item.company, item.ticker, item.sector);
        });
        suggBox.appendChild(div);
      });
      suggBox.classList.add("open");
    }

    async function addCompany(company, ticker, sector) {
      addBtn.disabled = true;
      showToast(`Screening ${company} (${ticker || "lookup"}) — fetching market data, news & synthesizing brief...`);
      try {
        const resp = await fetch("/api/add", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ company, ticker, sector }),
        });
        const json = await resp.json();
        if (!resp.ok || json.error) {
          showToast(`Error: ${json.error || resp.statusText}`, true);
          return;
        }
        DATA = json.items || DATA;
        rebuildSectorDropdown();
        render();
        showToast(`Added ${json.item.company_name} (${json.item.verification_status})!`);
        openDrawer(json.item);
      } catch (err) {
        showToast(`Request failed: ${err}`, true);
      } finally {
        addBtn.disabled = false;
      }
    }

    if (IS_LIVE_APP) {
      searchInput.addEventListener("focus", () => fetchSuggestions(searchInput.value));
      searchInput.addEventListener("input", () => {
        clearTimeout(searchTimer);
        searchTimer = setTimeout(() => fetchSuggestions(searchInput.value), 180);
      });
      searchInput.addEventListener("keydown", e => {
        if (e.key === "Enter") {
          e.preventDefault();
          suggBox.classList.remove("open");
          const val = searchInput.value.trim();
          if (!val) return;
          if (lastSuggestions.length > 0) {
            const top = lastSuggestions[0];
            searchInput.value = "";
            addCompany(top.company, top.ticker, top.sector);
          } else {
            searchInput.value = "";
            addCompany(val, val.includes(".") || val === val.toUpperCase() ? val : "", "");
          }
        }
      });
      addBtn.addEventListener("click", () => {
        const val = searchInput.value.trim();
        if (!val) { fetchSuggestions(""); searchInput.focus(); return; }
        suggBox.classList.remove("open");
        searchInput.value = "";
        if (lastSuggestions.length > 0) {
          const top = lastSuggestions[0];
          addCompany(top.company, top.ticker, top.sector);
        } else {
          addCompany(val, val.includes(".") || val === val.toUpperCase() ? val : "", "");
        }
      });
      refreshBtn.addEventListener("click", async () => {
        refreshBtn.disabled = true;
        showToast("Refreshing live market data, news & briefs for all companies...");
        try {
          const resp = await fetch("/api/refresh", { method: "POST" });
          const json = await resp.json();
          if (json.items) {
            DATA = json.items;
            rebuildSectorDropdown();
            render();
            showToast(`Refreshed ${DATA.length} companies!`);
          }
        } catch (err) {
          showToast(`Refresh failed: ${err}`, true);
        } finally {
          refreshBtn.disabled = false;
        }
      });
      document.addEventListener("click", e => {
        if (!e.target.closest(".search-wrap")) suggBox.classList.remove("open");
      });
    }

    document.querySelectorAll("#statusFilters .filter-btn").forEach(btn => {
      btn.addEventListener("click", () => {
        document.querySelectorAll("#statusFilters .filter-btn").forEach(b => b.classList.remove("active"));
        btn.classList.add("active");
        activeStatus = btn.dataset.status;
        render();
      });
    });
    sectorSelect.addEventListener("change", () => { activeSector = sectorSelect.value; render(); });

    function escapeHtml(str) {
      return str.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
    }

    function formatInline(text) {
      let s = escapeHtml(text);
      s = s.replace(/\[([^\]]+)\]\((https?:\/\/[^\s)]+)\)/g, '<a href="$2" target="_blank" rel="noopener">$1</a>');
      s = s.replace(/\*\*([^*]+)\*\*/g, '<strong>$1</strong>');
      s = s.replace(/`([^`]+)`/g, '<code style="background:#f1f5f9;padding:1px 5px;border-radius:4px;font-size:12px;">$1</code>');
      s = s.replace(/\*([^*]+)\*/g, '<em>$1</em>');
      s = s.replace(/\[Source\s+(\d+)\]/g, '<span class="src-badge">Source $1</span>');
      s = s.replace(/\[Doc\s*(\d+)\s*,\s*p\.\s*(\d+)\]/gi, '<span class="page-badge">Doc $1 · p. $2</span>');
      s = s.replace(/\[p\.\s*(\d+)\]/gi, '<span class="page-badge">p. $1</span>');
      return s;
    }

    function renderMarkdown(md) {
      const lines = (md || "").split(/\r?\n/);
      let html = "";
      let inList = false;
      for (const raw of lines) {
        const line = raw.trim();
        if (!line || line === "---" || line.startsWith("# M&A Target Screening Brief:") || line.startsWith("**Generated:**")) {
          if (inList) { html += "</ul>"; inList = false; }
          continue;
        }
        if (line.startsWith("### Mandatory Human Review Checklist") || line.startsWith("- [ ]")) {
          if (inList) { html += "</ul>"; inList = false; }
          continue;
        }
        if (line.startsWith("## ")) {
          if (inList) { html += "</ul>"; inList = false; }
          html += `<h2>${formatInline(line.slice(3))}</h2>`;
        } else if (line.startsWith("### ")) {
          if (inList) { html += "</ul>"; inList = false; }
          html += `<h3>${formatInline(line.slice(4))}</h3>`;
        } else if (line.startsWith("- ") || line.startsWith("* ")) {
          if (!inList) { html += "<ul>"; inList = true; }
          html += `<li>${formatInline(line.slice(2))}</li>`;
        } else {
          if (inList) { html += "</ul>"; inList = false; }
          html += `<p>${formatInline(line)}</p>`;
        }
      }
      if (inList) html += "</ul>";
      return html;
    }

    function renderSparklineSvg(points, dates, currency, isPos) {
      if (!points || points.length < 2) return "";
      const w = 620, h = 132;
      const padL = 56, padR = 14, padT = 14, padB = 26;
      const plotW = w - padL - padR;
      const plotH = h - padT - padB;
      const min = Math.min(...points), max = Math.max(...points);
      const mid = (min + max) / 2;
      const span = max - min || 1;
      const coords = points.map((v, i) => {
        const x = padL + (i / (points.length - 1)) * plotW;
        const y = padT + plotH - ((v - min) / span) * plotH;
        return `${x.toFixed(1)},${y.toFixed(1)}`;
      }).join(" ");
      const stroke = isPos ? "#15803d" : "#b91c1c";
      const dList = dates && dates.length === points.length ? dates : [];
      const dStart = dList.length ? dList[0] : "Start";
      const dMid = dList.length ? dList[Math.floor(dList.length / 2)] : "";
      const dEnd = dList.length ? dList[dList.length - 1] : "Latest";
      const ccy = currency ? ` ${currency}` : "";
      const yTop = padT, yMid = padT + plotH / 2, yBot = padT + plotH;

      return `
        <div class="spark-card">
          <div class="spark-header">
            <span>Share Price Trend (Weekly Closes${ccy ? " in" + ccy : ""})</span>
            <span>Low: ${min.toFixed(1)}${ccy} &bull; High: ${max.toFixed(1)}${ccy}</span>
          </div>
          <svg viewBox="0 0 ${w} ${h}" style="width:100%;height:132px;display:block;">
            <line x1="${padL}" y1="${yTop}" x2="${w - padR}" y2="${yTop}" stroke="#e2e8f0" stroke-dasharray="3 3" />
            <line x1="${padL}" y1="${yMid}" x2="${w - padR}" y2="${yMid}" stroke="#e2e8f0" stroke-dasharray="3 3" />
            <line x1="${padL}" y1="${yBot}" x2="${w - padR}" y2="${yBot}" stroke="#cbd5e1" />
            <line x1="${padL}" y1="${yTop}" x2="${padL}" y2="${yBot}" stroke="#cbd5e1" />
            <text x="${padL - 8}" y="${yTop + 4}" text-anchor="end" font-size="10.5" fill="#64748b">${max.toFixed(1)}</text>
            <text x="${padL - 8}" y="${yMid + 4}" text-anchor="end" font-size="10.5" fill="#64748b">${mid.toFixed(1)}</text>
            <text x="${padL - 8}" y="${yBot + 4}" text-anchor="end" font-size="10.5" fill="#64748b">${min.toFixed(1)}</text>
            <text x="${padL}" y="${h - 6}" text-anchor="start" font-size="10.5" fill="#64748b">${escapeHtml(dStart)}</text>
            <text x="${padL + plotW / 2}" y="${h - 6}" text-anchor="middle" font-size="10.5" fill="#64748b">${escapeHtml(dMid)}</text>
            <text x="${w - padR}" y="${h - 6}" text-anchor="end" font-size="10.5" fill="#64748b">${escapeHtml(dEnd)}</text>
            <polyline fill="none" stroke="${stroke}" stroke-width="2.5" stroke-linejoin="round" stroke-linecap="round" points="${coords}" />
          </svg>
        </div>
      `;
    }

    function openDrawer(row) {
      currentDrawerCompany = row.company_name;
      document.getElementById("drawerTitle").textContent = row.company_name;
      document.getElementById("drawerMeta").textContent =
        `${row.ticker || "Private"}${row.exchange ? " • " + row.exchange : ""} • ${row.sector || "N/A"} • Status: ${row.verification_status}`;

      const retVal = row.return_1y_pct !== "" && row.return_1y_pct != null ? parseFloat(row.return_1y_pct) : null;
      const retClass = retVal != null ? (retVal >= 0 ? "ret-pos" : "ret-neg") : "";
      const retText = retVal != null ? `${retVal >= 0 ? "+" : ""}${retVal.toFixed(1)}%` : "N/A";
      const priceText = row.price ? `${row.price} ${row.currency || ""}` : "Private / N/A";
      const ebitdaText = row.ebitda
        ? `${row.ebitda}${row.ebitda_margin_pct != null ? " (" + row.ebitda_margin_pct + "%)" : ""}`
        : "N/A";
      const evText = row.ev_to_ebitda != null ? `${row.ev_to_ebitda}x` : "N/A";

      document.getElementById("drawerMetrics").innerHTML = `
        <div class="metrics-strip">
          <div class="metric-box"><div class="mlabel">Share Price</div><div class="mval">${priceText}</div></div>
          <div class="metric-box"><div class="mlabel">1Y Return</div><div class="mval ${retClass}">${retText}</div></div>
          <div class="metric-box"><div class="mlabel">Market Cap</div><div class="mval">${row.market_cap || "N/A"}</div></div>
          <div class="metric-box"><div class="mlabel">TTM Revenue</div><div class="mval">${row.revenue || "N/A"}</div></div>
          <div class="metric-box"><div class="mlabel">TTM EBITDA</div><div class="mval" style="font-size:14.5px;">${ebitdaText}</div></div>
          <div class="metric-box"><div class="mlabel">EV / EBITDA</div><div class="mval">${evText}</div></div>
        </div>
      `;

      const links = [];
      if (row.latest_report_url) {
        links.push(`<a class="report-btn" href="${row.latest_report_url}" target="_blank" rel="noopener">📄 Latest Report: ${escapeHtml((row.latest_report_title || "Open Report").slice(0, 52))} ↗</a>`);
      }
      if (row.ticker) {
        links.push(`<a class="report-btn" href="https://finance.yahoo.com/quote/${encodeURIComponent(row.ticker)}/financials" target="_blank" rel="noopener">📊 Financials (Yahoo) ↗</a>`);
      }
      if (IS_LIVE_APP) {
        links.push(`<button type="button" class="report-btn pptx-btn" id="exportDeckBtn">📽 Export 4-Slide Pitch Deck ⬇</button>`);
        links.push(`<button type="button" class="report-btn" id="exportTearBtn" style="cursor:pointer;font-family:inherit;">📄 1-Slide Tear Sheet ⬇</button>`);
      }
      document.getElementById("drawerLinks").innerHTML = links.length ? `<div class="report-links">${links.join("")}</div>` : "";
      const pptxStatus = document.getElementById("pptxStatus");
      pptxStatus.style.display = "none";
      pptxStatus.textContent = "";
      const deckBtn = document.getElementById("exportDeckBtn");
      if (deckBtn) {
        deckBtn.addEventListener("click", () => exportPptxForCompany(row.company_name, deckBtn, pptxStatus, "deck"));
      }
      const tearBtn = document.getElementById("exportTearBtn");
      if (tearBtn) {
        tearBtn.addEventListener("click", () => exportPptxForCompany(row.company_name, tearBtn, pptxStatus, "tearsheet"));
      }

      document.getElementById("drawerSparkline").innerHTML = renderSparklineSvg(row.sparkline, row.sparkline_dates, row.currency, retVal === null || retVal >= 0);
      document.getElementById("drawerBrief").innerHTML = renderMarkdown(row.brief_markdown);
      renderDdSection(row);
      renderReviewChecklist(row);
      document.getElementById("drawerBackdrop").classList.add("open");
    }

    async function exportPptxForCompany(companyName, btn, statusEl, mode = "deck") {
      btn.disabled = true;
      statusEl.style.display = "block";
      statusEl.style.color = "#0284c7";
      const label = mode === "tearsheet" ? "1-slide Tear Sheet" : "4-slide M&A Pitch Deck";
      statusEl.textContent = `Generating ${label}...`;
      try {
        const resp = await fetch(`/api/export/pptx?company=${encodeURIComponent(companyName)}&mode=${encodeURIComponent(mode)}`);
        if (!resp.ok) {
          let errMsg = resp.statusText;
          try {
            const errJson = await resp.json();
            if (errJson.error) errMsg = errJson.error;
          } catch (_) {}
          statusEl.style.color = "#b91c1c";
          statusEl.textContent = `Export failed: ${errMsg}`;
          return;
        }
        const blob = await resp.blob();
        const url = URL.createObjectURL(blob);
        const a = document.createElement("a");
        const slug = companyName.toLowerCase().replace(/[^a-z0-9]+/g, "_").replace(/^_|_$/g, "") || "target";
        const suffix = mode === "tearsheet" ? "tear_sheet" : "pitch_deck";
        a.href = url;
        a.download = `${slug}_${suffix}.pptx`;
        document.body.appendChild(a);
        a.click();
        a.remove();
        URL.revokeObjectURL(url);
        statusEl.style.color = "#15803d";
        statusEl.textContent = `Downloaded ${slug}_${suffix}.pptx (also saved in output/).`;
      } catch (err) {
        statusEl.style.color = "#b91c1c";
        statusEl.textContent = `Export error: ${err}`;
      } finally {
        btn.disabled = false;
      }
    }

    function getCompanyDdDocs(row) {
      if (Array.isArray(row.dd_documents) && row.dd_documents.length > 0) {
        return row.dd_documents;
      }
      if (row.dd_document && row.dd_document.filename) {
        return [Object.assign({ doc_id: "legacy_001", report_type: "Financial Report" }, row.dd_document)];
      }
      return [];
    }

    function displayDdResult(result) {
      const box = document.getElementById("ddAnswerBox");
      const bodyEl = document.getElementById("ddAnswerBody");
      const pill = document.getElementById("ddVerifyPill");
      const meta = document.getElementById("ddEngineMeta");
      const legendEl = document.getElementById("ddDocLegend");
      const excDetails = document.getElementById("ddExcerptsDetails");
      const excList = document.getElementById("ddExcerptsList");

      box.style.display = "block";
      const isCompare = result.mode === "compare";

      if (result.verified) {
        const citedCount = isCompare
          ? (result.cited || []).length
          : (result.cited_pages || []).length;
        pill.className = "pill review-pill-approved";
        pill.textContent = isCompare
          ? `✓ Multi-Doc Citations Verified (${citedCount} cited)`
          : `✓ Page Citations Verified (${citedCount} cited)`;
      } else {
        pill.className = "pill review-pill-progress";
        if (isCompare && result.invalid && result.invalid.length) {
          pill.textContent = `Review Needed (unverified: ${result.invalid.map(x => `Doc ${x.doc} p.${x.page}`).join(", ")})`;
        } else if (result.invalid_pages && result.invalid_pages.length) {
          pill.textContent = `Review Needed (unverified: p. ${result.invalid_pages.join(", ")})`;
        } else {
          pill.textContent = "Review Needed (no citations)";
        }
      }

      const scopeInfo = result.scope_label ? ` • ${result.scope_label}` : "";
      const timeInfo = result.asked_at ? ` • ${result.asked_at}` : "";
      meta.textContent = `${result.engine || ""}${scopeInfo}${timeInfo}`;

      const docMap = result.doc_map || [];
      if (isCompare && docMap.length >= 2) {
        legendEl.style.display = "flex";
        legendEl.innerHTML = docMap.map(d =>
          `<span class="dd-legend-pill"><strong>Doc ${d.doc}:</strong> ${escapeHtml(d.filename)} (${escapeHtml(d.report_type || "Report")})</span>`
        ).join("");
      } else {
        legendEl.style.display = "none";
        legendEl.innerHTML = "";
      }

      bodyEl.innerHTML = renderMarkdown(result.answer || "");

      const excerpts = result.excerpts || [];
      if (excerpts.length) {
        excList.innerHTML = excerpts.map(ex => {
          const header = ex.doc
            ? `Doc ${ex.doc} · ${escapeHtml(ex.filename || "")} · Page ${ex.page}`
            : `Page ${ex.page}`;
          return `<div class="dd-excerpt-item"><strong>${header}:</strong> ${escapeHtml(ex.snippet || "")}</div>`;
        }).join("");
        excDetails.style.display = "block";
      } else {
        excDetails.style.display = "none";
      }
    }

    function renderDdHistory(row) {
      const histBox = document.getElementById("ddHistoryBox");
      const histList = document.getElementById("ddHistoryList");
      const hist = Array.isArray(row.dd_history) ? row.dd_history : [];
      if (!hist.length) {
        histBox.style.display = "none";
        histList.innerHTML = "";
        return;
      }
      histBox.style.display = "block";
      histList.innerHTML = "";
      hist.forEach(entry => {
        const btn = document.createElement("button");
        btn.type = "button";
        btn.className = "dd-history-btn";
        const qShort = (entry.question || "").length > 68 ? entry.question.slice(0, 65) + "..." : (entry.question || "");
        btn.innerHTML = `<span>${escapeHtml(qShort)}</span><span style="color:var(--muted);white-space:nowrap;font-size:11px;">${escapeHtml(entry.scope_label || "")}</span>`;
        btn.addEventListener("click", () => {
          document.getElementById("ddQuestionInput").value = entry.question || "";
          displayDdResult(entry);
        });
        histList.appendChild(btn);
      });
    }

    function renderDdDocsListAndScope(row, preferredScope = null) {
      const docs = getCompanyDdDocs(row);
      const badge = document.getElementById("ddDocBadge");
      const listEl = document.getElementById("ddDocsList");
      const scopeBar = document.getElementById("ddScopeBar");
      const scopeSelect = document.getElementById("ddScopeSelect");
      const compareChip = document.getElementById("ddCompareChip");

      if (!docs.length) {
        badge.className = "pill review-pill-pending";
        badge.textContent = "No PDFs saved";
        listEl.innerHTML = "";
        scopeBar.style.display = "none";
        compareChip.style.display = "none";
        return;
      }

      badge.className = "pill review-pill-approved";
      badge.textContent = docs.length === 1
        ? `1 report saved`
        : `${docs.length} reports saved`;

      listEl.innerHTML = "";
      docs.forEach(doc => {
        const div = document.createElement("div");
        div.className = "dd-doc-item";
        const rtype = doc.report_type || "Financial Report";
        const isQ = rtype.toLowerCase().includes("quarterly");
        const openLink = doc.has_pdf === false
          ? ""
          : `<a class="review-open-link" href="/api/dd/file?company=${encodeURIComponent(row.company_name)}&doc_id=${encodeURIComponent(doc.doc_id)}" target="_blank" rel="noopener">Open PDF ↗</a>`;
        div.innerHTML = `
          <div class="dd-doc-info">
            <span class="dd-type-tag ${isQ ? "quarterly" : ""}">${escapeHtml(rtype)}</span>
            <strong>${escapeHtml(doc.filename)}</strong>
            <span style="color:var(--muted);font-size:11.5px;">(${doc.page_count || 0} pages)</span>
          </div>
          <div class="dd-doc-actions">
            ${openLink}
            <button type="button" class="remove-btn" title="Delete saved PDF">&times;</button>
          </div>
        `;
        div.querySelector(".remove-btn").addEventListener("click", async () => {
          const resp = await fetch("/api/dd/delete", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ company: row.company_name, doc_id: doc.doc_id }),
          });
          const json = await resp.json();
          if (resp.ok && json.items) {
            DATA = json.items;
            const updated = DATA.find(x => x.company_name === row.company_name) || row;
            renderDdDocsListAndScope(updated);
          }
        });
        listEl.appendChild(div);
      });

      scopeBar.style.display = "flex";
      const prevVal = preferredScope || scopeSelect.value;
      scopeSelect.innerHTML = "";
      if (docs.length >= 2) {
        const optAll = document.createElement("option");
        optAll.value = "ALL";
        optAll.textContent = `Compare All Reports (${docs.length})`;
        scopeSelect.appendChild(optAll);
        compareChip.style.display = "inline-block";
      } else {
        compareChip.style.display = "none";
      }
      docs.forEach(doc => {
        const opt = document.createElement("option");
        opt.value = doc.doc_id;
        opt.textContent = `${doc.filename} (${doc.report_type || "Report"})`;
        scopeSelect.appendChild(opt);
      });
      if ([...scopeSelect.options].some(o => o.value === prevVal)) {
        scopeSelect.value = prevVal;
      } else if (docs.length >= 2) {
        scopeSelect.value = "ALL";
      } else {
        scopeSelect.value = docs[0].doc_id;
      }
    }

    function renderDdSection(row) {
      const card = document.getElementById("ddCard");
      if (!IS_LIVE_APP) {
        card.style.display = "none";
        return;
      }
      card.style.display = "block";
      document.getElementById("ddUploadStatus").textContent = "";
      document.getElementById("ddQuestionInput").value = "";
      document.getElementById("ddPdfInput").value = "";
      const docs = getCompanyDdDocs(row);
      renderDdDocsListAndScope(row, docs.length >= 2 ? "ALL" : (docs[0] ? docs[0].doc_id : null));
      renderDdHistory(row);

      const hist = Array.isArray(row.dd_history) ? row.dd_history : [];
      if (hist.length) {
        displayDdResult(hist[0]);
      } else {
        document.getElementById("ddAnswerBox").style.display = "none";
      }
    }

    async function askDdQuestion(questionText, forceScope = null) {
      if (!IS_LIVE_APP || !currentDrawerCompany) return;
      const q = (questionText || "").trim();
      if (!q) return;
      const scopeSelect = document.getElementById("ddScopeSelect");
      const docId = forceScope || (scopeSelect && scopeSelect.value ? scopeSelect.value : "ALL");
      const askBtn = document.getElementById("ddAskBtn");
      const box = document.getElementById("ddAnswerBox");
      const bodyEl = document.getElementById("ddAnswerBody");
      const pill = document.getElementById("ddVerifyPill");
      const meta = document.getElementById("ddEngineMeta");
      const excDetails = document.getElementById("ddExcerptsDetails");

      askBtn.disabled = true;
      box.style.display = "block";
      pill.className = "pill review-pill-progress";
      pill.textContent = docId === "ALL" ? "Comparing reports..." : "Analyzing PDF...";
      meta.textContent = "";
      document.getElementById("ddDocLegend").style.display = "none";
      bodyEl.innerHTML = "<p>Searching pages and generating cited answer...</p>";
      excDetails.style.display = "none";

      try {
        const resp = await fetch("/api/dd/ask", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ company: currentDrawerCompany, question: q, doc_id: docId }),
        });
        const json = await resp.json();
        if (!resp.ok || json.error) {
          pill.className = "pill pill-review";
          pill.textContent = "Action Required";
          bodyEl.innerHTML = `<p style="color:#b91c1c;">${escapeHtml(json.error || resp.statusText)}</p>`;
          return;
        }
        if (json.items) {
          DATA = json.items;
          const updated = DATA.find(x => x.company_name === currentDrawerCompany);
          if (updated) renderDdHistory(updated);
        }
        displayDdResult(json);
      } catch (err) {
        pill.className = "pill pill-review";
        pill.textContent = "Error";
        bodyEl.innerHTML = `<p style="color:#b91c1c;">Request failed: ${escapeHtml(String(err))}</p>`;
      } finally {
        askBtn.disabled = false;
      }
    }

    document.getElementById("ddPdfInput").addEventListener("change", e => {
      const file = e.target.files && e.target.files[0];
      if (!file || !currentDrawerCompany) return;
      const reportType = document.getElementById("ddReportTypeSelect").value || "auto";
      const statusEl = document.getElementById("ddUploadStatus");
      statusEl.style.color = "#0284c7";
      statusEl.textContent = `Saving & indexing ${file.name}...`;
      const reader = new FileReader();
      reader.onload = async () => {
        try {
          const dataUrl = String(reader.result || "");
          const b64 = dataUrl.includes(",") ? dataUrl.split(",", 2)[1] : dataUrl;
          const resp = await fetch("/api/dd/upload", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
              company: currentDrawerCompany,
              filename: file.name,
              report_type: reportType,
              pdf_base64: b64,
            }),
          });
          const json = await resp.json();
          if (!resp.ok || json.error) {
            statusEl.style.color = "#b91c1c";
            statusEl.textContent = `Upload failed: ${json.error || resp.statusText}`;
            return;
          }
          DATA = json.items || DATA;
          const updated = DATA.find(x => x.company_name === currentDrawerCompany);
          const doc = json.dd_document;
          const newDocsCount = (json.dd_documents || []).length;
          if (updated) {
            renderDdDocsListAndScope(updated, newDocsCount >= 2 ? "ALL" : doc.doc_id);
          }
          statusEl.style.color = "#15803d";
          statusEl.textContent = newDocsCount >= 2
            ? `Saved ${doc.filename} (${doc.text_pages} text pages). You can now compare all ${newDocsCount} reports!`
            : `Saved ${doc.filename} (${doc.text_pages} text pages). Ready for questions!`;
          e.target.value = "";
        } catch (err) {
          statusEl.style.color = "#b91c1c";
          statusEl.textContent = `Upload error: ${err}`;
        }
      };
      reader.readAsDataURL(file);
    });

    document.querySelectorAll("#ddQuickChips .dd-chip").forEach(chip => {
      chip.addEventListener("click", () => {
        const q = chip.dataset.q || chip.textContent;
        const forceAll = chip.dataset.compare === "1" ? "ALL" : null;
        document.getElementById("ddQuestionInput").value = q;
        askDdQuestion(q, forceAll);
      });
    });

    document.getElementById("ddAskBtn").addEventListener("click", () => {
      askDdQuestion(document.getElementById("ddQuestionInput").value);
    });

    document.getElementById("ddQuestionInput").addEventListener("keydown", e => {
      if (e.key === "Enter") {
        e.preventDefault();
        askDdQuestion(e.target.value);
      }
    });

    const REVIEW_PROMPTS = [
      "Cross-check financial figures & ownership against primary filings (Annual Report / Q-reports).",
      "Confirm strategic overlap with relevant Business Area leaders.",
      "Verify all cited external URLs are current and authoritative."
    ];
    let currentDrawerCompany = null;

    function updateReviewProgressUI() {
      const boxes = [...document.querySelectorAll("#reviewItemsContainer input[type='checkbox']")];
      const done = boxes.filter(b => b.checked).length;
      const pct = Math.round((done / REVIEW_PROMPTS.length) * 100);
      const fill = document.getElementById("reviewProgressFill");
      const badge = document.getElementById("reviewBadge");
      fill.style.width = `${pct}%`;
      fill.classList.toggle("done", done === 3);
      badge.className = "pill " + (done === 3 ? "review-pill-approved" : done > 0 ? "review-pill-progress" : "review-pill-pending");
      badge.textContent = done === 3 ? "✓ Approved — Executive Ready" : `${done} / 3 Completed`;
      boxes.forEach(b => b.closest(".review-item").classList.toggle("checked", b.checked));
    }

    function renderReviewChecklist(row) {
      currentDrawerCompany = row.company_name;
      const rev = row.review || {};
      const checks = rev.checks || [false, false, false];
      const notes = rev.notes || ["", "", ""];
      const links = rev.links || ["", "", ""];
      const container = document.getElementById("reviewItemsContainer");
      container.innerHTML = "";

      REVIEW_PROMPTS.forEach((labelText, idx) => {
        const itemDiv = document.createElement("div");
        itemDiv.className = "review-item" + (checks[idx] ? " checked" : "");
        const linkVal = links[idx] || "";
        itemDiv.innerHTML = `
          <label>
            <input type="checkbox" data-idx="${idx}" ${checks[idx] ? "checked" : ""} />
            <span>${labelText}</span>
          </label>
          <div class="review-fields">
            <input type="text" class="review-input rev-note" data-idx="${idx}" placeholder="Add analyst comment / finding..." value="${escapeHtml(notes[idx] || "")}" />
            <div class="review-link-wrap">
              <input type="url" class="review-input rev-link" data-idx="${idx}" placeholder="Evidence link (https://...)" value="${escapeHtml(linkVal)}" />
              <a class="review-open-link" data-link-idx="${idx}" href="${escapeHtml(linkVal)}" target="_blank" rel="noopener" style="display:${linkVal.startsWith("http") ? "inline-block" : "none"};">Open ↗</a>
            </div>
          </div>
        `;
        const cb = itemDiv.querySelector("input[type='checkbox']");
        cb.addEventListener("change", updateReviewProgressUI);
        const linkInput = itemDiv.querySelector(".rev-link");
        const openA = itemDiv.querySelector(".review-open-link");
        linkInput.addEventListener("input", () => {
          const v = linkInput.value.trim();
          if (v.startsWith("http://") || v.startsWith("https://")) {
            openA.href = v;
            openA.style.display = "inline-block";
          } else {
            openA.style.display = "none";
          }
        });
        container.appendChild(itemDiv);
      });

      document.getElementById("reviewerNameInput").value = rev.reviewer || "";
      document.getElementById("reviewSaveStatus").textContent = rev.updated_at ? `Saved ${rev.updated_at}` : "";
      document.getElementById("saveReviewBtn").style.display = IS_LIVE_APP ? "inline-block" : "none";
      updateReviewProgressUI();
    }

    document.getElementById("saveReviewBtn").addEventListener("click", async () => {
      if (!IS_LIVE_APP || !currentDrawerCompany) return;
      const checks = [...document.querySelectorAll("#reviewItemsContainer input[type='checkbox']")].map(b => b.checked);
      const notes = [...document.querySelectorAll("#reviewItemsContainer .rev-note")].map(i => i.value.trim());
      const links = [...document.querySelectorAll("#reviewItemsContainer .rev-link")].map(i => i.value.trim());
      const reviewer = document.getElementById("reviewerNameInput").value.trim();
      const statusEl = document.getElementById("reviewSaveStatus");
      statusEl.textContent = "Saving...";
      try {
        const resp = await fetch("/api/review", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ company: currentDrawerCompany, checks, notes, links, reviewer }),
        });
        const json = await resp.json();
        if (!resp.ok || json.error) {
          statusEl.textContent = `Error: ${json.error || resp.statusText}`;
          return;
        }
        DATA = json.items || DATA;
        render();
        statusEl.textContent = `Saved ${json.item.review.updated_at}`;
      } catch (err) {
        statusEl.textContent = `Save failed: ${err}`;
      }
    });

    document.getElementById("closeDrawer").addEventListener("click", () => {
      document.getElementById("drawerBackdrop").classList.remove("open");
    });
    document.getElementById("drawerBackdrop").addEventListener("click", e => {
      if (e.target.id === "drawerBackdrop") e.target.classList.remove("open");
    });

    function render() {
      const rows = DATA.filter(d =>
        (activeStatus === "ALL" || d.verification_status === activeStatus) &&
        (activeSector === "ALL" || d.sector === activeSector)
      );

      const total = rows.length;
      const passCount = rows.filter(r => r.verification_status === "PASS").length;
      const reviewCount = total - passCount;
      const passPct = total ? Math.round((passCount / total) * 100) : 0;
      const avgSrc = total ? (rows.reduce((s, r) => s + r.sources_found, 0) / total).toFixed(1) : "0.0";

      const rets = rows
        .map(r => (r.return_1y_pct !== "" && r.return_1y_pct != null ? parseFloat(r.return_1y_pct) : null))
        .filter(v => v !== null && !Number.isNaN(v));
      const avgRetEl = document.getElementById("kpiAvgRet");
      if (rets.length) {
        const avgR = rets.reduce((a, b) => a + b, 0) / rets.length;
        avgRetEl.textContent = `${avgR >= 0 ? "+" : ""}${avgR.toFixed(1)}%`;
        avgRetEl.style.color = avgR >= 0 ? "var(--pass)" : "var(--review)";
      } else {
        avgRetEl.textContent = "—";
        avgRetEl.style.color = "var(--navy)";
      }

      document.getElementById("kpiTotal").textContent = total;
      document.getElementById("kpiPass").textContent = passCount;
      document.getElementById("kpiPassPct").textContent = `${passPct}% passed automated citation check`;
      document.getElementById("kpiAvgSources").textContent = avgSrc;

      const donut = document.getElementById("donutChart");
      donut.style.background = total
        ? `conic-gradient(#16a34a 0% ${passPct}%, #dc2626 ${passPct}% 100%)`
        : "#e2e8f0";
      document.getElementById("donutPct").textContent = `${passPct}%`;
      document.getElementById("donutLegend").innerHTML = `
        <div class="legend-item"><span class="dot" style="background:#16a34a;"></span><strong>PASS:</strong> ${passCount} (${passPct}%)</div>
        <div class="legend-item"><span class="dot" style="background:#dc2626;"></span><strong>NEEDS_REVIEW:</strong> ${reviewCount} (${total ? 100 - passPct : 0}%)</div>
      `;

      const maxVal = Math.max(1, ...rows.map(r => Math.max(r.sources_found, r.citations_used)));
      document.getElementById("barChart").innerHTML = rows.map(r => `
        <div class="bar-row">
          <div class="bar-header">
            <strong>${r.company_name}</strong>
            <span style="color:var(--muted);">${r.sources_found} sources / ${r.citations_used} cited</span>
          </div>
          <div class="bar-track"><div class="bar-fill-src" style="width:${(r.sources_found / maxVal) * 100}%"></div></div>
          <div class="bar-track"><div class="bar-fill-cit" style="width:${(r.citations_used / maxVal) * 100}%"></div></div>
        </div>
      `).join("");

      const tbody = document.getElementById("tableBody");
      tbody.innerHTML = "";
      rows.forEach(r => {
        const tr = document.createElement("tr");
        const pillClass = r.verification_status === "PASS" ? "pill-pass" : "pill-review";
        const retVal = r.return_1y_pct !== "" && r.return_1y_pct != null ? parseFloat(r.return_1y_pct) : null;
        const retHtml = retVal != null
          ? `<span class="${retVal >= 0 ? "ret-pos" : "ret-neg"}">${retVal >= 0 ? "+" : ""}${retVal.toFixed(1)}%</span>`
          : "—";
        const priceHtml = r.price ? `${r.price} ${r.currency || ""}` : "—";
        const rev = r.review || {};
        const revDone = rev.done_count || 0;
        const revPill = revDone === 3
          ? '<span class="pill review-pill-approved">✓ Approved</span>'
          : revDone > 0
            ? `<span class="pill review-pill-progress">${revDone}/3 In Review</span>`
            : '<span class="pill review-pill-pending">Pending</span>';
        tr.innerHTML = `
          <td><strong>${r.company_name}</strong></td>
          <td><code style="font-size:12px;">${r.ticker || "—"}</code></td>
          <td>${r.sector || "—"}</td>
          <td>${priceHtml}</td>
          <td>${retHtml}</td>
          <td><span class="pill ${pillClass}">${r.verification_status}</span></td>
          <td>${revPill}</td>
          <td>${r.sources_found}</td>
          <td style="color:var(--muted);font-size:12px;">${r.engine}</td>
          ${IS_LIVE_APP ? '<td><button class="remove-btn" title="Remove">&times;</button></td>' : ""}
        `;
        tr.addEventListener("click", e => {
          if (e.target.closest(".remove-btn")) return;
          openDrawer(r);
        });
        if (IS_LIVE_APP) {
          tr.querySelector(".remove-btn").addEventListener("click", async e => {
            e.stopPropagation();
            const resp = await fetch("/api/remove", {
              method: "POST",
              headers: { "Content-Type": "application/json" },
              body: JSON.stringify({ company: r.company_name }),
            });
            const json = await resp.json();
            if (json.items) {
              DATA = json.items;
              rebuildSectorDropdown();
              render();
            }
          });
        }
        tbody.appendChild(tr);
      });
    }

    render();
  </script>
</body>
</html>
"""
