# M&A Target Screening & Intelligence Pipeline (`ma-brief-agent`)

An automated Python workflow for early-stage M&A target screening and competitor intelligence. Given a single company or a batch CSV pipeline, the tool fetches external data via public HTTP APIs, optionally synthesizes an executive screening brief using the Gemini REST API, runs automated citation verification, and outputs source-linked Markdown briefs plus an Excel/Power BI-ready CSV summary.

Built with **zero external runtime dependencies** (Python standard library only) so it runs reliably out of the box.

## Architecture

```text
Target CSV / CLI  ──▶  fetchers.py (Wikipedia REST API + Google News RSS)
                             │
                             ▼
                       analyzer.py (Gemini REST API w/ strict citation rules
                                    OR deterministic offline fallback)
                             │
                             ▼
                       verifier.py (Citation & structure verification gate)
                             │
                             ▼
                       renderer.py (Markdown Brief + Human Review Checklist
                                    + pipeline_summary.csv + dashboard.html)
```

## Key Design Principles
- **Source-grounded AI output:** Every factual claim is tied to a numbered source (`[Source 1]`, `[Source 2]`) with its original URL and timestamp.
- **Automated quality gate (`verifier.py`):** Flags missing citations, invalid/hallucinated source indices, and missing sections before output is marked `PASS`.
- **Human-in-the-loop by default:** Every generated brief includes a mandatory **Human Review Checklist** before executive or Board distribution.
- **Repeatable batch automation:** Processes a full M&A pipeline from `data/sample_targets.csv` and exports a structured `output/pipeline_summary.csv`.

## Quick Start

### 1. Run the offline demo (no API key or network required)
```bash
python main.py --demo
```

### 2. Screen a single live target company
```bash
python main.py --company "Trimble Inc." --ticker TRMB --sector "Geospatial Tech"
```

### 3. Batch-process an M&A target pipeline
```bash
python main.py --batch data/sample_targets.csv
```

### 4. Enable AI synthesis with the Gemini API (optional)
Set `GEMINI_API_KEY` in your environment before running:

```powershell
$env:GEMINI_API_KEY="your_api_key_here"
python main.py --company "Trimble Inc." --ticker TRMB
```

To force deterministic mode even when a key is set, pass `--no-llm`.

## Run Unit Tests
```bash
python -m unittest discover -s tests -v
```
