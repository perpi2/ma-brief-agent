from __future__ import annotations

import base64
import csv
import json
import os
import re
import threading
import urllib.parse
import uuid
import webbrowser
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from ma_brief_agent.fetchers import search_companies
from ma_brief_agent.pdf_dd import (
    answer_dd_multi_question,
    answer_dd_question,
    extract_pdf_pages,
)
from ma_brief_agent.pptx_export import build_pitch_deck_pptx, build_tear_sheet_pptx
from ma_brief_agent.renderer import (
    render_dashboard_html,
    slugify,
    write_html_dashboard,
    write_pipeline_summary_csv,
)
from main import process_target

BASE_DIR = Path(__file__).resolve().parent
DATA_CSV = BASE_DIR / "data" / "swedish_targets.csv"
TEMPLATE_PPTX = BASE_DIR / "templates" / "corporate_template.pptx"
OUTPUT_DIR = BASE_DIR / "output"
DD_CACHE_DIR = OUTPUT_DIR / "dd_cache"
STATE_FILE = OUTPUT_DIR / "pipeline_state.json"
HOST = "127.0.0.1"
PORT = 8765

_LOCK = threading.Lock()
_STATE: List[Dict[str, Any]] = []


def _load_dotenv() -> None:
    """Load key=value pairs from .env into os.environ if present."""
    env_path = BASE_DIR / ".env"
    if not env_path.exists():
        return
    for raw in env_path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        k = k.strip()
        v = v.strip().strip('"').strip("'")
        if k and v and k not in os.environ:
            os.environ[k] = v


def _save_state() -> None:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    STATE_FILE.write_text(json.dumps(_STATE, ensure_ascii=False, indent=2), encoding="utf-8")

    # Keep pipeline_summary.csv and static dashboard.html in sync
    rows: List[Dict[str, str]] = []
    briefs: Dict[str, str] = {}
    extras: Dict[str, Dict[str, Any]] = {}
    for item in _STATE:
        rows.append(
            {
                "company_name": item.get("company_name", ""),
                "ticker": item.get("ticker", ""),
                "sector": item.get("sector", ""),
                "price": str(item.get("price", "")),
                "currency": item.get("currency", ""),
                "return_1y_pct": str(item.get("return_1y_pct", "")),
                "sources_found": str(item.get("sources_found", 0)),
                "citations_used": str(item.get("citations_used", 0)),
                "verification_status": item.get("verification_status", "PASS"),
                "engine": item.get("engine", ""),
                "brief_path": item.get("brief_path", ""),
            }
        )
        briefs[item["company_name"]] = item.get("brief_markdown", "")
        extras[item["company_name"]] = {
            "week52_high": item.get("week52_high"),
            "week52_low": item.get("week52_low"),
            "exchange": item.get("exchange"),
            "market_cap": item.get("market_cap"),
            "revenue": item.get("revenue"),
            "ebitda": item.get("ebitda"),
            "ebitda_margin_pct": item.get("ebitda_margin_pct"),
            "ev_to_ebitda": item.get("ev_to_ebitda"),
            "sparkline": item.get("sparkline") or [],
            "sparkline_dates": item.get("sparkline_dates") or [],
            "latest_report_title": item.get("latest_report_title"),
            "latest_report_url": item.get("latest_report_url"),
            "review": item.get("review") or {},
            "dd_document": item.get("dd_document"),
            "dd_documents": item.get("dd_documents") or [],
            "dd_history": item.get("dd_history") or [],
        }

    write_pipeline_summary_csv(OUTPUT_DIR, rows)
    write_html_dashboard(OUTPUT_DIR, rows, briefs, extras)


def _load_initial_state() -> None:
    global _STATE
    if STATE_FILE.exists():
        try:
            _STATE = json.loads(STATE_FILE.read_text(encoding="utf-8"))
            _migrate_legacy_dd_cache()
            return
        except Exception:
            pass

    csv_summary = OUTPUT_DIR / "pipeline_summary.csv"
    if csv_summary.exists():
        loaded: List[Dict[str, Any]] = []
        with csv_summary.open("r", encoding="utf-8") as fh:
            for row in csv.DictReader(fh):
                brief_path = Path(row.get("brief_path", ""))
                if not brief_path.is_absolute():
                    brief_path = BASE_DIR / brief_path
                brief_md = brief_path.read_text(encoding="utf-8") if brief_path.exists() else ""
                loaded.append(
                    {
                        **row,
                        "sources_found": int(row.get("sources_found") or 0),
                        "citations_used": int(row.get("citations_used") or 0),
                        "brief_markdown": brief_md,
                        "sparkline": [],
                    }
                )
        if loaded:
            _STATE = loaded
            _save_state()
            return

    _STATE = []


def _append_to_targets_csv(company: str, ticker: str, sector: str) -> None:
    DATA_CSV.parent.mkdir(parents=True, exist_ok=True)
    existing = []
    if DATA_CSV.exists():
        with DATA_CSV.open("r", encoding="utf-8") as fh:
            existing = list(csv.DictReader(fh))
    if any(r.get("company", "").strip().lower() == company.lower() for r in existing):
        return
    existing.append({"company": company, "ticker": ticker, "sector": sector})
    with DATA_CSV.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=["company", "ticker", "sector"])
        writer.writeheader()
        writer.writerows(existing)


def _infer_report_type(filename: str) -> str:
    low = (filename or "").lower()
    if re.search(r"\b(q[1-4]|kvartal|interim|delår|delars|halvår)\b", low) or re.search(r"[-_](q[1-4])[-_.]", low):
        return "Quarterly Report"
    if re.search(r"(annual|årsredovisning|arsredovisning|bokslut|\bar[-_])", low):
        return "Annual Report"
    return "Financial Report"


def _company_dd_dir(company_name: str) -> Path:
    return DD_CACHE_DIR / slugify(company_name)


def _dd_cache_path(company_name: str) -> Path:
    return DD_CACHE_DIR / f"{slugify(company_name)}_dd.json"


def _save_dd_document(
    company_name: str,
    filename: str,
    report_type: str,
    pdf_bytes: bytes,
    pages: List[Tuple[int, str]],
) -> Dict[str, Any]:
    comp_dir = _company_dd_dir(company_name)
    comp_dir.mkdir(parents=True, exist_ok=True)
    doc_id = f"{slugify(Path(filename).stem)[:32]}_{uuid.uuid4().hex[:6]}"
    uploaded_at = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    resolved_type = report_type.strip() if report_type and report_type.strip().lower() != "auto" else _infer_report_type(filename)

    pdf_path = comp_dir / f"{doc_id}.pdf"
    json_path = comp_dir / f"{doc_id}.json"
    if pdf_bytes:
        pdf_path.write_bytes(pdf_bytes)
    payload = {
        "doc_id": doc_id,
        "filename": filename,
        "report_type": resolved_type,
        "uploaded_at": uploaded_at,
        "pages": [[int(p), text] for p, text in pages],
    }
    json_path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")

    return {
        "doc_id": doc_id,
        "filename": filename,
        "report_type": resolved_type,
        "page_count": len(pages),
        "text_pages": sum(1 for _, t in pages if t),
        "uploaded_at": uploaded_at,
        "has_pdf": bool(pdf_bytes),
    }


def _load_dd_document(company_name: str, doc_id: str) -> Optional[Dict[str, Any]]:
    safe_id = Path(doc_id).name
    path = _company_dd_dir(company_name) / f"{safe_id}.json"
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None


def _delete_dd_document(company_name: str, doc_id: str) -> None:
    safe_id = Path(doc_id).name
    comp_dir = _company_dd_dir(company_name)
    for ext in (".json", ".pdf"):
        target = comp_dir / f"{safe_id}{ext}"
        if target.exists():
            try:
                target.unlink()
            except Exception:
                pass


def _migrate_legacy_dd_cache() -> None:
    """Migrate single-file legacy DD cache entries into per-company multi-PDF storage."""
    changed = False
    for item in _STATE:
        company = item.get("company_name", "")
        if not company:
            continue
        docs_list = item.get("dd_documents")
        legacy_meta = item.get("dd_document")
        if docs_list:
            continue
        legacy_path = _dd_cache_path(company)
        if not legacy_meta and not legacy_path.exists():
            continue
        if legacy_path.exists():
            try:
                data = json.loads(legacy_path.read_text(encoding="utf-8"))
                filename = str(data.get("filename") or (legacy_meta or {}).get("filename") or "filing.pdf")
                pages = [(int(p), str(t)) for p, t in (data.get("pages") or [])]
                comp_dir = _company_dd_dir(company)
                comp_dir.mkdir(parents=True, exist_ok=True)
                doc_id = "legacy_001"
                report_type = _infer_report_type(filename)
                uploaded_at = str((legacy_meta or {}).get("uploaded_at") or datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"))
                (comp_dir / f"{doc_id}.json").write_text(
                    json.dumps(
                        {
                            "doc_id": doc_id,
                            "filename": filename,
                            "report_type": report_type,
                            "uploaded_at": uploaded_at,
                            "pages": [[p, t] for p, t in pages],
                        },
                        ensure_ascii=False,
                    ),
                    encoding="utf-8",
                )
                item["dd_documents"] = [
                    {
                        "doc_id": doc_id,
                        "filename": filename,
                        "report_type": report_type,
                        "page_count": len(pages),
                        "text_pages": sum(1 for _, t in pages if t),
                        "uploaded_at": uploaded_at,
                        "has_pdf": (comp_dir / f"{doc_id}.pdf").exists(),
                    }
                ]
                changed = True
            except Exception:
                pass
    if changed:
        _save_state()


def _run_target_and_store(company: str, ticker: str, sector: str) -> Dict[str, Any]:
    row, brief_md, extra = process_target(
        company_name=company,
        output_dir=OUTPUT_DIR,
        ticker=ticker or None,
        sector=sector or None,
        use_llm=True,
    )
    entry: Dict[str, Any] = {
        **row,
        "sources_found": int(row.get("sources_found") or 0),
        "citations_used": int(row.get("citations_used") or 0),
        "brief_markdown": brief_md,
        **extra,
    }
    with _LOCK:
        prev = next(
            (x for x in _STATE if x.get("company_name", "").lower() == company.lower()),
            None,
        )
        if prev:
            if prev.get("review") and not entry.get("review"):
                entry["review"] = prev["review"]
            if prev.get("dd_document") and not entry.get("dd_document"):
                entry["dd_document"] = prev["dd_document"]
            if prev.get("dd_documents") and not entry.get("dd_documents"):
                entry["dd_documents"] = prev["dd_documents"]
            if prev.get("dd_history") and not entry.get("dd_history"):
                entry["dd_history"] = prev["dd_history"]
        _STATE[:] = [
            x for x in _STATE if x.get("company_name", "").lower() != company.lower()
        ]
        _STATE.insert(0, entry)
        _append_to_targets_csv(company, ticker, sector)
        _save_state()
    return entry


class DashboardHandler(BaseHTTPRequestHandler):
    def log_message(self, format: str, *args: Any) -> None:
        return  # Keep terminal clean

    def _send_json(self, obj: Any, status: int = 200) -> None:
        raw = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def _read_json_body(self) -> Dict[str, Any]:
        length = int(self.headers.get("Content-Length", "0"))
        if length <= 0:
            return {}
        return json.loads(self.rfile.read(length).decode("utf-8"))

    def do_GET(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        if parsed.path in ("/", "/index.html"):
            with _LOCK:
                html = render_dashboard_html(
                    _STATE,
                    live_app=True,
                    gemini_active=bool(os.environ.get("GEMINI_API_KEY")),
                )
            raw = html.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)
            return

        if parsed.path == "/api/data":
            with _LOCK:
                self._send_json(
                    {
                        "items": _STATE,
                        "gemini_active": bool(os.environ.get("GEMINI_API_KEY")),
                    }
                )
            return

        if parsed.path == "/api/search":
            qs = urllib.parse.parse_qs(parsed.query)
            q = (qs.get("q") or [""])[0]
            results = search_companies(q, max_results=8)
            self._send_json({"results": results})
            return

        if parsed.path == "/api/dd/file":
            qs = urllib.parse.parse_qs(parsed.query)
            company = (qs.get("company") or [""])[0].strip()
            doc_id = (qs.get("doc_id") or [""])[0].strip()
            if not company or not doc_id:
                self._send_json({"error": "Missing 'company' or 'doc_id'."}, status=400)
                return
            safe_id = Path(doc_id).name
            pdf_path = _company_dd_dir(company) / f"{safe_id}.pdf"
            if not pdf_path.exists():
                self._send_json({"error": "Original PDF file not found."}, status=404)
                return
            meta = _load_dd_document(company, safe_id) or {}
            fname = str(meta.get("filename") or f"{safe_id}.pdf").replace('"', "")
            pdf_bytes = pdf_path.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "application/pdf")
            self.send_header("Content-Disposition", f'inline; filename="{fname}"')
            self.send_header("Content-Length", str(len(pdf_bytes)))
            self.end_headers()
            self.wfile.write(pdf_bytes)
            return

        if parsed.path == "/api/export/pptx":
            try:
                qs = urllib.parse.parse_qs(parsed.query)
                company = (qs.get("company") or [""])[0].strip()
                mode = (qs.get("mode") or ["deck"])[0].strip().lower()
                if not company:
                    self._send_json({"error": "Missing 'company' query parameter."}, status=400)
                    return
                with _LOCK:
                    target_item = next(
                        (x for x in _STATE if x.get("company_name", "").lower() == company.lower()),
                        None,
                    )
                if target_item is None:
                    self._send_json({"error": f"Company '{company}' not found."}, status=404)
                    return
                tpl = TEMPLATE_PPTX if TEMPLATE_PPTX.exists() else None
                if mode == "tearsheet":
                    pptx_bytes = build_tear_sheet_pptx(target_item, template_path=tpl)
                    filename = f"{slugify(company)}_tear_sheet.pptx"
                else:
                    pptx_bytes = build_pitch_deck_pptx(target_item, template_path=tpl)
                    filename = f"{slugify(company)}_pitch_deck.pptx"
                OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
                (OUTPUT_DIR / filename).write_bytes(pptx_bytes)

                self.send_response(200)
                self.send_header(
                    "Content-Type",
                    "application/vnd.openxmlformats-officedocument.presentationml.presentation",
                )
                self.send_header(
                    "Content-Disposition", f'attachment; filename="{filename}"'
                )
                self.send_header("Content-Length", str(len(pptx_bytes)))
                self.end_headers()
                self.wfile.write(pptx_bytes)
            except Exception as exc:
                self._send_json({"error": str(exc)}, status=500)
            return

        self.send_error(404, "Not Found")

    def do_POST(self) -> None:
        parsed = urllib.parse.urlparse(self.path)

        if parsed.path == "/api/add":
            try:
                body = self._read_json_body()
                company = (body.get("company") or "").strip()
                ticker = (body.get("ticker") or "").strip()
                sector = (body.get("sector") or "").strip()
                if not company and ticker:
                    company = ticker
                if not company:
                    self._send_json({"error": "Provide a company name or ticker."}, status=400)
                    return
                entry = _run_target_and_store(company, ticker, sector)
                self._send_json({"item": entry, "items": _STATE})
            except Exception as exc:
                self._send_json({"error": str(exc)}, status=500)
            return

        if parsed.path == "/api/review":
            try:
                body = self._read_json_body()
                company = (body.get("company") or "").strip().lower()
                checks = [bool(c) for c in (body.get("checks") or [False, False, False])[:3]]
                notes = [str(n or "").strip() for n in (body.get("notes") or ["", "", ""])[:3]]
                links = [str(l or "").strip() for l in (body.get("links") or ["", "", ""])[:3]]
                reviewer = str(body.get("reviewer") or "").strip()
                done_count = sum(1 for c in checks if c)
                status = "APPROVED" if done_count == 3 else ("IN_REVIEW" if done_count > 0 else "PENDING")
                review_obj = {
                    "checks": checks,
                    "notes": notes,
                    "links": links,
                    "reviewer": reviewer,
                    "status": status,
                    "done_count": done_count,
                    "updated_at": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
                }
                updated_item = None
                with _LOCK:
                    for item in _STATE:
                        if item.get("company_name", "").lower() == company:
                            item["review"] = review_obj
                            updated_item = item
                            break
                    if updated_item is None:
                        self._send_json({"error": "Company not found."}, status=404)
                        return
                    _save_state()
                self._send_json({"item": updated_item, "items": _STATE})
            except Exception as exc:
                self._send_json({"error": str(exc)}, status=500)
            return

        if parsed.path == "/api/dd/upload":
            try:
                body = self._read_json_body()
                company = (body.get("company") or "").strip()
                filename = (body.get("filename") or "filing.pdf").strip()
                report_type = (body.get("report_type") or "auto").strip()
                pdf_b64 = (body.get("pdf_base64") or "").strip()
                if not company or not pdf_b64:
                    self._send_json(
                        {"error": "Provide 'company' and non-empty 'pdf_base64'."}, status=400
                    )
                    return
                if "," in pdf_b64 and pdf_b64.startswith("data:"):
                    pdf_b64 = pdf_b64.split(",", 1)[1]
                pdf_bytes = base64.b64decode(pdf_b64)
                if not pdf_bytes:
                    self._send_json({"error": "Uploaded PDF is empty."}, status=400)
                    return
                pages = extract_pdf_pages(pdf_bytes)
                doc_meta = _save_dd_document(company, filename, report_type, pdf_bytes, pages)
                with _LOCK:
                    matched = None
                    for item in _STATE:
                        if item.get("company_name", "").lower() == company.lower():
                            docs = list(item.get("dd_documents") or [])
                            # Replace existing entry if same filename is re-uploaded
                            for old in list(docs):
                                if old.get("filename", "").lower() == filename.lower():
                                    _delete_dd_document(company, str(old.get("doc_id", "")))
                                    docs.remove(old)
                            docs.append(doc_meta)
                            item["dd_documents"] = docs
                            item["dd_document"] = doc_meta
                            matched = item
                            break
                    if matched is None:
                        self._send_json({"error": f"Company '{company}' not found."}, status=404)
                        return
                    _save_state()
                self._send_json(
                    {
                        "dd_document": doc_meta,
                        "dd_documents": matched["dd_documents"],
                        "items": _STATE,
                    }
                )
            except Exception as exc:
                self._send_json({"error": str(exc)}, status=500)
            return

        if parsed.path == "/api/dd/delete":
            try:
                body = self._read_json_body()
                company = (body.get("company") or "").strip()
                doc_id = (body.get("doc_id") or "").strip()
                if not company or not doc_id:
                    self._send_json({"error": "Provide 'company' and 'doc_id'."}, status=400)
                    return
                with _LOCK:
                    matched = None
                    for item in _STATE:
                        if item.get("company_name", "").lower() == company.lower():
                            docs = [
                                d for d in (item.get("dd_documents") or [])
                                if d.get("doc_id") != doc_id
                            ]
                            _delete_dd_document(company, doc_id)
                            item["dd_documents"] = docs
                            item["dd_document"] = docs[-1] if docs else None
                            matched = item
                            break
                    if matched is None:
                        self._send_json({"error": f"Company '{company}' not found."}, status=404)
                        return
                    _save_state()
                self._send_json({"dd_documents": matched["dd_documents"], "items": _STATE})
            except Exception as exc:
                self._send_json({"error": str(exc)}, status=500)
            return

        if parsed.path == "/api/dd/ask":
            try:
                body = self._read_json_body()
                company = (body.get("company") or "").strip()
                question = (body.get("question") or "").strip()
                requested_doc_id = (body.get("doc_id") or "ALL").strip()
                if not company or not question:
                    self._send_json(
                        {"error": "Provide both 'company' and 'question'."}, status=400
                    )
                    return

                with _LOCK:
                    target_item = next(
                        (x for x in _STATE if x.get("company_name", "").lower() == company.lower()),
                        None,
                    )
                if target_item is None:
                    self._send_json({"error": f"Company '{company}' not found."}, status=404)
                    return

                meta_docs = list(target_item.get("dd_documents") or [])
                loaded_docs: List[Dict[str, Any]] = []
                if requested_doc_id.upper() == "ALL":
                    for meta in meta_docs:
                        cached = _load_dd_document(company, str(meta.get("doc_id", "")))
                        if cached:
                            loaded_docs.append(
                                {
                                    "doc_id": cached.get("doc_id", ""),
                                    "filename": str(cached.get("filename") or meta.get("filename") or "filing.pdf"),
                                    "report_type": str(cached.get("report_type") or meta.get("report_type") or "Financial Report"),
                                    "pages": [(int(p), str(t)) for p, t in (cached.get("pages") or [])],
                                }
                            )
                    scope_label = f"All Reports ({len(loaded_docs)})"
                else:
                    cached = _load_dd_document(company, requested_doc_id)
                    if cached:
                        fname = str(cached.get("filename") or "filing.pdf")
                        loaded_docs.append(
                            {
                                "doc_id": cached.get("doc_id", requested_doc_id),
                                "filename": fname,
                                "report_type": str(cached.get("report_type") or "Financial Report"),
                                "pages": [(int(p), str(t)) for p, t in (cached.get("pages") or [])],
                            }
                        )
                        scope_label = fname
                    else:
                        scope_label = requested_doc_id

                if not loaded_docs:
                    self._send_json(
                        {"error": "No saved PDF reports found for this company yet. Upload a PDF first."},
                        status=400,
                    )
                    return

                if len(loaded_docs) >= 2:
                    result = answer_dd_multi_question(
                        company_name=company,
                        docs=loaded_docs,
                        question=question,
                    )
                else:
                    single = loaded_docs[0]
                    result = answer_dd_question(
                        company_name=company,
                        filename=single["filename"],
                        pages=single["pages"],
                        question=question,
                    )
                    result["mode"] = "single"
                    result["doc_map"] = [
                        {
                            "doc": 1,
                            "doc_id": single["doc_id"],
                            "filename": single["filename"],
                            "report_type": single["report_type"],
                        }
                    ]

                asked_at = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
                history_entry = {
                    "question": question,
                    "scope_label": scope_label,
                    "answer": result.get("answer", ""),
                    "verified": bool(result.get("verified")),
                    "engine": result.get("engine", ""),
                    "mode": result.get("mode", "single"),
                    "doc_map": result.get("doc_map") or [],
                    "cited": result.get("cited") or [],
                    "cited_pages": result.get("cited_pages") or [],
                    "invalid": result.get("invalid") or [],
                    "invalid_pages": result.get("invalid_pages") or [],
                    "retrieved_pages": result.get("retrieved_pages") or [],
                    "excerpts": result.get("excerpts") or [],
                    "asked_at": asked_at,
                }
                with _LOCK:
                    for item in _STATE:
                        if item.get("company_name", "").lower() == company.lower():
                            hist = list(item.get("dd_history") or [])
                            hist.insert(0, history_entry)
                            item["dd_history"] = hist[:6]
                            break
                    _save_state()

                result["scope_label"] = scope_label
                result["asked_at"] = asked_at
                result["items"] = _STATE
                self._send_json(result)
            except Exception as exc:
                self._send_json({"error": str(exc)}, status=500)
            return

        if parsed.path == "/api/remove":
            try:
                body = self._read_json_body()
                company = (body.get("company") or "").strip().lower()
                with _LOCK:
                    _STATE[:] = [
                        x for x in _STATE if x.get("company_name", "").lower() != company
                    ]
                    _save_state()
                self._send_json({"items": _STATE})
            except Exception as exc:
                self._send_json({"error": str(exc)}, status=500)
            return

        if parsed.path == "/api/refresh":
            try:
                targets: List[Dict[str, str]] = []
                with _LOCK:
                    if _STATE:
                        targets = [
                            {
                                "company": x.get("company_name", ""),
                                "ticker": x.get("ticker", ""),
                                "sector": x.get("sector", ""),
                            }
                            for x in _STATE
                        ]
                if not targets and DATA_CSV.exists():
                    with DATA_CSV.open("r", encoding="utf-8") as fh:
                        targets = list(csv.DictReader(fh))

                for t in targets:
                    if t.get("company"):
                        _run_target_and_store(
                            t["company"], t.get("ticker", ""), t.get("sector", "")
                        )
                self._send_json({"items": _STATE})
            except Exception as exc:
                self._send_json({"error": str(exc)}, status=500)
            return

        self.send_error(404, "Not Found")


def main() -> None:
    _load_dotenv()
    _load_initial_state()
    url = f"http://{HOST}:{PORT}"
    gemini_status = "ACTIVE" if os.environ.get("GEMINI_API_KEY") else "FALLBACK (set GEMINI_API_KEY in .env)"
    print("============================================================")
    print("  M&A Target Screening & Intelligence App (ma-brief-agent)")
    print(f"  Running at: {url}")
    print(f"  Gemini AI:  {gemini_status}")
    print("  Close this window or press Ctrl+C to stop the app.")
    print("============================================================")
    threading.Timer(0.8, lambda: webbrowser.open(url)).start()
    server = ThreadingHTTPServer((HOST, PORT), DashboardHandler)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down M&A Brief Agent...")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
