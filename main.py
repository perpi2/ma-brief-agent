from __future__ import annotations

import argparse
import csv
from pathlib import Path
from typing import Dict, List, Optional

from ma_brief_agent.analyzer import analyze_dossier
from ma_brief_agent.fetchers import build_company_dossier, build_demo_dossier
from ma_brief_agent.renderer import (
    render_markdown_brief,
    write_brief,
    write_html_dashboard,
    write_pipeline_summary_csv,
)
from ma_brief_agent.verifier import verify_analysis


def process_target(
    company_name: str,
    output_dir: Path,
    ticker: Optional[str] = None,
    sector: Optional[str] = None,
    use_llm: bool = True,
    demo: bool = False,
) -> tuple[Dict[str, str], str]:
    dossier = (
        build_demo_dossier(company_name=company_name, ticker=ticker or "TRMB", sector=sector or "Industrial Tech")
        if demo
        else build_company_dossier(company_name=company_name, ticker=ticker, sector=sector)
    )
    analysis_md, mode_label = analyze_dossier(dossier, use_llm=use_llm)
    verification = verify_analysis(analysis_md, dossier)
    final_md = render_markdown_brief(dossier, analysis_md, verification, mode_label)
    brief_path = write_brief(output_dir, company_name, final_md)

    row = {
        "company_name": company_name,
        "ticker": ticker or "",
        "sector": sector or "",
        "sources_found": str(len(dossier.sources)),
        "citations_used": str(len(verification.cited_indices)),
        "verification_status": "PASS" if verification.passed else "NEEDS_REVIEW",
        "engine": mode_label,
        "brief_path": str(brief_path),
    }
    return row, final_md


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Automated M&A Target Screening & Intelligence Pipeline"
    )
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--company", help="Single target company name (e.g. 'Trimble Inc.')")
    group.add_argument("--batch", type=Path, help="Path to CSV file with columns: company,ticker,sector")
    group.add_argument("--demo", action="store_true", help="Run offline demo with sample target data")

    parser.add_argument("--ticker", help="Optional stock ticker (used with --company)")
    parser.add_argument("--sector", help="Optional industry sector (used with --company)")
    parser.add_argument("--output", type=Path, default=Path("output"), help="Output directory")
    parser.add_argument(
        "--no-llm",
        action="store_true",
        help="Skip Gemini API call and use deterministic fallback synthesis",
    )
    args = parser.parse_args()

    use_llm = not args.no_llm
    summary_rows: List[Dict[str, str]] = []
    briefs_by_company: Dict[str, str] = {}

    if args.demo:
        row, brief_md = process_target("Trimble Inc.", args.output, ticker="TRMB", sector="Geospatial & Industrial Tech", use_llm=use_llm, demo=True)
        summary_rows.append(row)
        briefs_by_company[row["company_name"]] = brief_md
    elif args.company:
        row, brief_md = process_target(args.company, args.output, ticker=args.ticker, sector=args.sector, use_llm=use_llm)
        summary_rows.append(row)
        briefs_by_company[row["company_name"]] = brief_md
    elif args.batch:
        with args.batch.open("r", encoding="utf-8") as fh:
            reader = csv.DictReader(fh)
            for rec in reader:
                name = (rec.get("company") or "").strip()
                if not name:
                    continue
                row, brief_md = process_target(
                    company_name=name,
                    output_dir=args.output,
                    ticker=(rec.get("ticker") or "").strip() or None,
                    sector=(rec.get("sector") or "").strip() or None,
                    use_llm=use_llm,
                )
                summary_rows.append(row)
                briefs_by_company[row["company_name"]] = brief_md

    csv_path = write_pipeline_summary_csv(args.output, summary_rows)
    html_path = write_html_dashboard(args.output, summary_rows, briefs_by_company)
    print(f"Processed {len(summary_rows)} target(s).")
    print(f" - CSV summary:    {csv_path}")
    print(f" - HTML dashboard: {html_path}")
    for r in summary_rows:
        print(f" - {r['company_name']}: {r['verification_status']} ({r['sources_found']} sources) -> {r['brief_path']}")


if __name__ == "__main__":
    main()
