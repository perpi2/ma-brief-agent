import tempfile
import unittest
from pathlib import Path

from ma_brief_agent.analyzer import generate_deterministic_analysis
from ma_brief_agent.fetchers import build_demo_dossier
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


if __name__ == "__main__":
    unittest.main()
