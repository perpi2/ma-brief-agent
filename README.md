# M&A Target Screening & Intelligence Pipeline (`ma-brief-agent`)

An automated Python workflow and local web app for M&A target screening, competitor intelligence, and preliminary due diligence. Given a single company, a batch CSV pipeline, or an interactive search in the dashboard, the tool fetches external data via public HTTP APIs (Wikipedia REST API, Yahoo Finance market/fundamental data, Google News RSS), synthesizes source-grounded executive briefs via the Gemini REST API, runs automated citation verification, and delivers:

- Source-linked Markdown briefs with a mandatory **Human Review Checklist**
- A Power BI/Excel-ready `output/pipeline_summary.csv`
- A local interactive web app (`app.py` / `start_app.bat`) with live ticker/name autocomplete, share-price charts, persistent analyst reviews with comments & evidence links
- **Annual & Quarterly Report Due Diligence Q&A (`pdf_dd.py`)** — upload and permanently save multiple PDFs per company (e.g., Annual Report + latest Q1–Q4 report), open saved PDFs inline, switch between individual reports or **Compare All Reports** with verified `[Doc K, p. N]` / `[p. N]` citations and persistent Q&A history
- **1-Slide Tear Sheet & 4-Slide IB Pitch Deck Export (`pptx_export.py`)** — generate either an executive 1-slide Company Tear Sheet or a full 4-slide IB Pitch Deck (`Cover`, `Executive Summary & KPIs`, `1Y Share Price Chart & 52W Range`, `Strategic Thesis & DD Sign-Off`), with drop-in corporate template support (`templates/corporate_template.pptx`)
- **Unified Nordic IB Executive Dashboard (`renderer.py`)** — flat institutional UI with live KPI cards, sortable pipeline table, interactive company drawer, and 9 automated unit tests

The core screening pipeline, CLI, unit tests, and HTML dashboard run on the **Python standard library alone**. Only the PDF Q&A and PowerPoint export features use optional packages listed in `requirements.txt`.

## Preview

### Executive Screening Dashboard & Quality Gate
![M&A Screening Dashboard Overview](docs/dashboard_overview.png)

### Nasdaq Stockholm Target Pipeline
![M&A Pipeline Table](docs/pipeline_table.png)

### Target Company Drawer — Live Market Metrics, Chart & Pitch Deck / Tear Sheet Export
![Sandvik Company Drawer](docs/company_drawer_sandvik.png)

### Multi-PDF Annual & Quarterly Report Due Diligence Q&A (Verified `[p. N]` Citations)
![Sandvik Annual Report PDF Due Diligence Q&A](docs/pdf_dd_qa_sandvik.png)

## Architecture

```text
Target CSV / CLI / Web App (app.py)
        │
        ├──▶ fetchers.py     (Wikipedia REST + Yahoo Finance Chart/Fundamentals + Google News RSS)
        ├──▶ analyzer.py     (Gemini REST API w/ strict citations OR deterministic fallback)
        ├──▶ verifier.py     (Automated [Source N] citation & structure gate)
        ├──▶ pdf_dd.py       (PDF page extraction, bilingual EN/SV retrieval, [p. N] verification)
        ├──▶ pptx_export.py  (1-slide Tear Sheet & 4-slide IB Pitch Deck w/ native charts & templates)
        └──▶ renderer.py     (Markdown Brief + Interactive Review + CSV + HTML Dashboard)
```

## Key Design Principles
- **Source-grounded AI output:** Every screening claim cites `[Source N]`, and every PDF due diligence answer cites exact page numbers (`[p. N]`).
- **Automated quality gates (`verifier.py`, `pdf_dd.py`):** Flags missing or invalid/hallucinated source/page citations before output is marked verified.
- **Human-in-the-loop by default:** Every target includes a persistent **Mandatory Human Review Checklist** with progress bar, analyst comments, clickable evidence URLs, and approval status.
- **Repeatable automation:** Processes full Nasdaq Stockholm / global pipelines from `data/swedish_targets.csv` or `data/sample_targets.csv` and keeps CSV & HTML dashboards in sync.

## Quick Start

### 1. Optional dependencies (for PDF Q&A and PowerPoint Tear Sheets)
```powershell
pip install -r requirements.txt
```

### 2. Configure Gemini API key (optional)
Copy `.env.example` to `.env` and add your key (`.env` is gitignored and never pushed to GitHub):
```powershell
Copy-Item .env.example .env
# Edit .env and set GEMINI_API_KEY=...
```

### 3. Launch the Interactive Local Web App
Double-click `start_app.bat` (or create a Desktop shortcut with `create_desktop_shortcut.ps1`), or run:
```powershell
python app.py
```
The dashboard opens at `http://127.0.0.1:8765`, where you can search companies by name/ticker, inspect charts & KPIs, upload annual/quarterly PDFs for Due Diligence Q&A, export 1-slide `.pptx` tear sheets, and save analyst reviews.

### 4. CLI Usage
```powershell
# Offline demo (no API key or network required)
python main.py --demo

# Single live target company
python main.py --company "Mycronic" --ticker MYCR.ST --sector "High-Precision Production Equipment"

# Batch-process Swedish Nasdaq Stockholm targets
python main.py --batch data/swedish_targets.csv
```
Pass `--no-llm` to force deterministic mode even when `GEMINI_API_KEY` is set.

## Run Unit Tests
```powershell
python -m unittest discover -s tests -v
```
