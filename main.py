from __future__ import annotations

import argparse
import csv
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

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
) -> Tuple[Dict[str, str], str, Dict[str, Any]]:
    dossier = (
        build_demo_dossier(
            company_name=company_name,
            ticker=ticker or "MYCR.ST",
            sector=sector or "High-Precision Production Equipment",
        )
        if demo
        else build_company_dossier(company_name=company_name, ticker=ticker, sector=sector)
    )
    analysis_md, mode_label = analyze_dossier(dossier, use_llm=use_llm)
    verification = verify_analysis(analysis_md, dossier)
    final_md = render_markdown_brief(dossier, analysis_md, verification, mode_label)
    brief_path = write_brief(output_dir, company_name, final_md)

    fin = dossier.financials
    row = {
        "company_name": company_name,
        "ticker": ticker or "",
        "sector": sector or "",
        "price": f"{fin.price:.2f}" if fin else "",
        "currency": fin.currency if fin else "",
        "return_1y_pct": f"{fin.return_1y_pct:.1f}" if (fin and fin.return_1y_pct is not None) else "",
        "sources_found": str(len(dossier.sources)),
        "citations_used": str(len(verification.cited_indices)),
        "verification_status": "PASS" if verification.passed else "NEEDS_REVIEW",
        "engine": mode_label,
        "brief_path": str(brief_path),
    }
    extra: Dict[str, Any] = {
        "week52_high": fin.week52_high if fin else None,
        "week52_low": fin.week52_low if fin else None,
        "exchange": fin.exchange if fin else None,
        "market_cap": fin.market_cap if fin else None,
        "revenue": fin.revenue if fin else None,
        "ebitda": fin.ebitda if fin else None,
        "ebitda_margin_pct": fin.ebitda_margin_pct if fin else None,
        "ev_to_ebitda": fin.ev_to_ebitda if fin else None,
        "sparkline": fin.sparkline if fin else [],
        "sparkline_dates": fin.sparkline_dates if fin else [],
        "latest_report_title": dossier.latest_report_title,
        "latest_report_url": dossier.latest_report_url,
    }
    return row, final_md, extra


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Automated M&A Target Screening & Intelligence Pipeline"
    )
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--company", help="Single target company name (e.g. 'Mycronic')")
    group.add_argument("--batch", type=Path, help="Path to CSV file with columns: company,ticker,sector")
    group.add_argument("--demo", action="store_true", help="Run offline demo with sample Swedish target data")

    parser.add_argument("--ticker", help="Optional stock ticker (e.g. 'MYCR.ST')")
    parser.add_argument("--sector", help="Optional industry sector")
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
    extras_by_company: Dict[str, Dict[str, Any]] = {}

    if args.demo:
        row, brief_md, extra = process_target(
            "Mycronic",
            args.output,
            ticker="MYCR.ST",
            sector="High-Precision Production Equipment",
            use_llm=use_llm,
            demo=True,
        )
        summary_rows.append(row)
        briefs_by_company[row["company_name"]] = brief_md
        extras_by_company[row["company_name"]] = extra
    elif args.company:
        row, brief_md, extra = process_target(
            args.company, args.output, ticker=args.ticker, sector=args.sector, use_llm=use_llm
        )
        summary_rows.append(row)
        briefs_by_company[row["company_name"]] = brief_md
        extras_by_company[row["company_name"]] = extra
    elif args.batch:
        with args.batch.open("r", encoding="utf-8") as fh:
            reader = csv.DictReader(fh)
            for rec in reader:
                name = (rec.get("company") or "").strip()
                if not name:
                    continue
                row, brief_md, extra = process_target(
                    company_name=name,
                    output_dir=args.output,
                    ticker=(rec.get("ticker") or "").strip() or None,
                    sector=(rec.get("sector") or "").strip() or None,
                    use_llm=use_llm,
                )
                summary_rows.append(row)
                briefs_by_company[row["company_name"]] = brief_md
                extras_by_company[row["company_name"]] = extra

    csv_path = write_pipeline_summary_csv(args.output, summary_rows)
    html_path = write_html_dashboard(args.output, summary_rows, briefs_by_company, extras_by_company)
    print(f"Processed {len(summary_rows)} target(s).")
    print(f" - CSV summary:    {csv_path}")
    print(f" - HTML dashboard: {html_path}")
    for r in summary_rows:
        price_info = f" | {r['price']} {r['currency']} ({r['return_1y_pct']}% 1Y)" if r["price"] else ""
        print(f" - {r['company_name']}: {r['verification_status']} ({r['sources_found']} sources){price_info} -> {r['brief_path']}")


if __name__ == "__main__":
    main()
