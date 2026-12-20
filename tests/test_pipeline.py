import importlib.util
import tempfile
import unittest
from pathlib import Path

from ma_brief_agent.analyzer import generate_deterministic_analysis
from ma_brief_agent.fetchers import build_demo_dossier
from ma_brief_agent.pdf_dd import answer_dd_question, verify_page_citations
from ma_brief_agent.renderer import render_markdown_brief, write_brief, write_pipeline_summary_csv
from ma_brief_agent.verifier import verify_analysis


class TestMABriefPipeline(unittest.TestCase):
    def test_deterministic_analysis_passes_verification(self) -> None:
        dossier = build_demo_dossier()
        analysis = generate_deterministic_analysis(dossier)
        report = verify_analysis(analysis, dossier)

        self.assertTrue(report.passed)
        self.assertEqual(report.invalid_citations, [])
        self.assertIn(1, report.cited_indices)

    def test_verifier_flags_hallucinated_citation(self) -> None:
        dossier = build_demo_dossier()
        bad_text = (
            "## Executive Summary\n"
            "Revenue grew 40% [Source 99].\n\n"
            "## Recent Strategic Developments\n- None\n\n"
            "## Preliminary Due Diligence Questions\n- Check filings."
        )
        report = verify_analysis(bad_text, dossier)

        self.assertFalse(report.passed)
        self.assertEqual(report.invalid_citations, [99])

    def test_render_and_export_outputs(self) -> None:
        dossier = build_demo_dossier()
        analysis = generate_deterministic_analysis(dossier)
        report = verify_analysis(analysis, dossier)
        md = render_markdown_brief(dossier, analysis, report, "deterministic-fallback")

        self.assertIn("Mandatory Human Review Checklist", md)
        self.assertIn("Mycronic", md)

        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp)
            brief_file = write_brief(out_dir, dossier.company_name, md)
            self.assertTrue(brief_file.exists())

            csv_file = write_pipeline_summary_csv(
                out_dir,
                [
                    {
                        "company_name": dossier.company_name,
                        "ticker": dossier.ticker or "",
                        "sector": dossier.sector or "",
                        "price": "384.50",
                        "currency": "SEK",
                        "return_1y_pct": "18.4",
                        "sources_found": str(len(dossier.sources)),
                        "citations_used": str(len(report.cited_indices)),
                        "verification_status": "PASS",
                        "engine": "deterministic-fallback",
                        "brief_path": str(brief_file),
                    }
                ],
            )
            self.assertTrue(csv_file.exists())
            self.assertIn("Mycronic", csv_file.read_text(encoding="utf-8"))

    def test_pdf_dd_retrieval_and_fallback_citations(self) -> None:
        pages = [
            (1, "Annual Report 2026 Overview and CEO Letter covering strategic priorities."),
            (12, "Segment breakdown: 68.5% of total revenue is recurring software and SaaS subscriptions."),
            (42, "Risk management: customer concentration in Northern Europe remains moderate."),
        ]
        result = answer_dd_question(
            company_name="Example Corp",
            filename="annual_report_2026.pdf",
            pages=pages,
            question="Hur stor del är återkommande mjukvara?",
            api_key=None,
            top_k=2,
        )
        self.assertTrue(result["verified"])
        self.assertIn(12, result["retrieved_pages"])
        self.assertIn(12, result["cited_pages"])
        self.assertEqual(result["invalid_pages"], [])

    def test_pdf_dd_citation_verifier_flags_invalid_page(self) -> None:
        check = verify_page_citations("Operating margin reached 25% [p. 99].", [1, 4, 12])
        self.assertFalse(check["verified"])
        self.assertEqual(check["invalid_pages"], [99])

    @unittest.skipUnless(importlib.util.find_spec("pptx"), "python-pptx not installed")
    def test_pptx_tear_sheet_export_smoke(self) -> None:
        from ma_brief_agent.pptx_export import build_tear_sheet_pptx

        dossier = build_demo_dossier()
        analysis = generate_deterministic_analysis(dossier)
        report = verify_analysis(analysis, dossier)
        md = render_markdown_brief(dossier, analysis, report, "deterministic-fallback")
        pptx_bytes = build_tear_sheet_pptx(
            {
                "company_name": dossier.company_name,
                "ticker": dossier.ticker,
                "sector": dossier.sector,
                "price": "384.50",
                "currency": "SEK",
                "return_1y_pct": "18.4",
                "market_cap": "37.6B SEK",
                "revenue": "6.8B SEK",
                "ebitda": "2.1B SEK",
                "ebitda_margin_pct": 30.9,
                "ev_to_ebitda": 16.8,
                "sources_found": len(dossier.sources),
                "verification_status": "PASS",
                "brief_markdown": md,
                "sparkline": dossier.financials.sparkline,
                "sparkline_dates": dossier.financials.sparkline_dates,
            }
        )
        self.assertTrue(pptx_bytes.startswith(b"PK"))
        self.assertGreater(len(pptx_bytes), 5000)


if __name__ == "__main__":
    unittest.main()
