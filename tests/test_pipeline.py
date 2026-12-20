import importlib.util
import io
import tempfile
import unittest
from pathlib import Path

from ma_brief_agent.analyzer import generate_deterministic_analysis
from ma_brief_agent.fetchers import build_demo_dossier
from ma_brief_agent.pdf_dd import (
    answer_dd_multi_question,
    answer_dd_question,
    verify_multi_doc_citations,
    verify_page_citations,
)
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

    def test_pdf_dd_multi_doc_comparison_and_verification(self) -> None:
        docs = [
            {
                "doc_id": "ar_2025",
                "filename": "example-ar-2025.pdf",
                "report_type": "Annual Report",
                "pages": [
                    (1, "Annual Report 2025 overview."),
                    (34, "Goodwill och kundrelationer uppgår till 213,4 mkr och prövas årligen."),
                ],
            },
            {
                "doc_id": "q3_2026",
                "filename": "example-q3-2026.pdf",
                "report_type": "Quarterly Report",
                "pages": [
                    (1, "Interim Report Q3 2026 summary."),
                    (8, "Goodwill uppgår till 143,9 mkr och omsättningen ökade i kvartalet."),
                ],
            },
        ]
        result = answer_dd_multi_question(
            company_name="Example Corp",
            docs=docs,
            question="Jämför rapporterna: vad har hänt med goodwill och omsättning?",
            api_key=None,
            top_k_per_doc=2,
        )
        self.assertEqual(result["mode"], "compare")
        self.assertTrue(result["verified"])
        self.assertEqual(len(result["doc_map"]), 2)
        self.assertIn(1, result["retrieved_by_doc"])
        self.assertIn(2, result["retrieved_by_doc"])
        self.assertEqual(result["invalid"], [])

    def test_multi_doc_citation_verifier_flags_invalid_doc_or_page(self) -> None:
        check = verify_multi_doc_citations(
            "Revenue grew [Doc 1, p. 12] while debt changed [Doc 3, p. 1] and risk [Doc 1, p. 99].",
            {1: [12, 34], 2: [8]},
        )
        self.assertFalse(check["verified"])
        self.assertEqual(check["cited"], [{"doc": 1, "page": 12}])
        self.assertEqual(
            check["invalid"],
            [{"doc": 1, "page": 99}, {"doc": 3, "page": 1}],
        )

    @unittest.skipUnless(importlib.util.find_spec("pptx"), "python-pptx not installed")
    def test_pptx_tear_sheet_export_smoke(self) -> None:
        from pptx import Presentation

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
                "week52_low": 310.0,
                "week52_high": 415.0,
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
        prs = Presentation(io.BytesIO(pptx_bytes))
        self.assertEqual(len(prs.slides), 1)
        self.assertTrue(any(shape.has_table for shape in prs.slides[0].shapes))

    @unittest.skipUnless(importlib.util.find_spec("pptx"), "python-pptx not installed")
    def test_pptx_pitch_deck_multi_slide_export(self) -> None:
        from pptx import Presentation

        from ma_brief_agent.pptx_export import build_pitch_deck_pptx

        dossier = build_demo_dossier()
        analysis = generate_deterministic_analysis(dossier)
        report = verify_analysis(analysis, dossier)
        md = render_markdown_brief(dossier, analysis, report, "deterministic-fallback")
        deck_bytes = build_pitch_deck_pptx(
            {
                "company_name": dossier.company_name,
                "ticker": dossier.ticker,
                "exchange": "Nasdaq Stockholm Large Cap",
                "sector": dossier.sector,
                "price": "384.50",
                "currency": "SEK",
                "return_1y_pct": "18.4",
                "week52_low": 310.0,
                "week52_high": 415.0,
                "market_cap": "37.6B SEK",
                "revenue": "6.8B SEK",
                "ebitda": "2.1B SEK",
                "ebitda_margin_pct": 30.9,
                "ev_to_ebitda": 16.8,
                "sources_found": len(dossier.sources),
                "citations_used": len(report.cited_indices),
                "verification_status": "PASS",
                "brief_markdown": md,
                "sparkline": dossier.financials.sparkline,
                "sparkline_dates": dossier.financials.sparkline_dates,
                "dd_documents": [{"report_type": "Annual Report", "filename": "mycronic_ar_2025.pdf"}],
                "dd_history": [
                    {
                        "question": "Recurring revenue split?",
                        "answer": "Aftermarket accounted for 38% of net sales [p. 14].",
                        "verified": True,
                    }
                ],
                "review": {
                    "status": "IN_PROGRESS",
                    "reviewer": "Per Pettersson Ihse",
                    "updated_at": "2026-12-20 22:00 UTC",
                    "checks": [True, False, True],
                    "notes": ["Reconciled with FY25 AR.", "", "All URLs verified."],
                    "links": ["https://example.com/ar25", "", ""],
                },
            }
        )
        self.assertTrue(deck_bytes.startswith(b"PK"))
        prs = Presentation(io.BytesIO(deck_bytes))
        self.assertEqual(len(prs.slides), 4)
        table_count = sum(
            1 for slide in prs.slides for shape in slide.shapes if shape.has_table
        )
        self.assertGreaterEqual(table_count, 3)


if __name__ == "__main__":
    unittest.main()
