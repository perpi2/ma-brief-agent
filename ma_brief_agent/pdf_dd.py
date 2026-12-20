from __future__ import annotations

import io
import json
import os
import re
import urllib.error
import urllib.request
from typing import Any, Dict, List, Optional, Tuple

from .analyzer import DEFAULT_GEMINI_MODEL

# Bilingual (EN + SV) financial keyword expansions to boost retrieval accuracy on Nordic filings
_SYNONYMS: Dict[str, List[str]] = {
    "revenue": ["omsättning", "nettoomsättning", "sales", "försäljning", "intäkter", "recurring", "återkommande", "saas", "software", "mjukvara"],
    "omsättning": ["revenue", "nettoomsättning", "sales", "recurring", "återkommande"],
    "recurring": ["återkommande", "subscription", "abonnemang", "saas", "software", "mjukvara", "service", "aftermarket"],
    "återkommande": ["recurring", "subscription", "saas", "software", "mjukvara"],
    "risk": ["risker", "risks", "uncertainty", "osäkerhet", "concentration", "koncentration", "förvaltningsberättelse", "cyber", "geopolitical", "supply"],
    "risker": ["risk", "risks", "förvaltningsberättelse", "osäkerhet", "kundkoncentration"],
    "ebitda": ["ebita", "ebit", "rörelseresultat", "operating", "margin", "marginal", "profitability", "lönsamhet"],
    "ebita": ["ebitda", "ebit", "rörelseresultat", "marginal", "margin"],
    "margin": ["marginal", "ebitda", "ebita", "gross", "bruttomarginal", "profitability"],
    "m&a": ["acquisition", "acquisitions", "förvärv", "divestiture", "avyttring", "goodwill", "synergy"],
    "acquisition": ["acquisitions", "förvärv", "m&a", "goodwill", "acquired"],
    "förvärv": ["acquisition", "acquisitions", "m&a", "goodwill"],
    "debt": ["skuld", "net debt", "nettoskuld", "leverage", "cash flow", "kassaflöde", "dividend", "utdelning"],
    "guidance": ["outlook", "utsikter", "target", "targets", "finansiella mål", "financial targets", "2026", "2027"],
    "customer": ["customers", "kund", "kunder", "concentration", "segment", "geography", "region"],
    "compare": ["jämför", "jämförelse", "change", "changed", "förändring", "utveckling", "hände", "hänt", "quarter", "kvartal", "ytd", "yoy", "trend"],
    "jämför": ["compare", "change", "utveckling", "förändring", "kvartal", "årsredovisning", "senaste"],
    "hänt": ["changed", "development", "utveckling", "förändring", "händelser", "events", "quarter", "kvartal"],
}

_STOPWORDS = {
    "the", "and", "for", "with", "that", "this", "from", "what", "which", "are", "how",
    "much", "their", "about", "does", "have", "into", "your", "och", "att", "det", "som",
    "för", "med", "vad", "hur", "stor", "del", "deras", "vilka", "nämns", "från", "eller",
}

PAGE_CITATION_RE = re.compile(r"\[p\.\s*(\d+)\]", re.IGNORECASE)
MULTI_CITATION_RE = re.compile(r"\[Doc\s*(\d+)\s*,\s*p\.\s*(\d+)\]", re.IGNORECASE)


def extract_pdf_pages(pdf_bytes: bytes) -> List[Tuple[int, str]]:
    """Extract text page-by-page from a PDF (1-indexed page numbers)."""
    try:
        from pypdf import PdfReader
    except ImportError as exc:
        raise RuntimeError(
            "Missing dependency 'pypdf'. Install it with: pip install -r requirements.txt"
        ) from exc

    reader = PdfReader(io.BytesIO(pdf_bytes))
    pages: List[Tuple[int, str]] = []
    for idx, page in enumerate(reader.pages, start=1):
        try:
            text = (page.extract_text() or "").strip()
        except Exception:
            text = ""
        # Normalize excessive whitespace while preserving paragraph breaks
        cleaned = re.sub(r"[ \t]+", " ", text)
        cleaned = re.sub(r"\n{3,}", "\n\n", cleaned)
        pages.append((idx, cleaned))
    return pages


def _tokenize(text: str) -> List[str]:
    return [t for t in re.findall(r"[a-zA-ZåäöÅÄÖ0-9&%-]{2,}", text.lower()) if t not in _STOPWORDS]


def retrieve_relevant_pages(
    pages: List[Tuple[int, str]],
    question: str,
    top_k: int = 6,
) -> List[Tuple[int, str]]:
    """Rank and select the most relevant pages from a filing for a given M&A question."""
    base_tokens = _tokenize(question)
    expanded: Dict[str, float] = {}
    for tok in base_tokens:
        expanded[tok] = max(expanded.get(tok, 0.0), 3.0)
        for syn in _SYNONYMS.get(tok, []):
            expanded[syn] = max(expanded.get(syn, 0.0), 1.4)

    scored: List[Tuple[float, int, str]] = []
    for page_num, text in pages:
        if not text:
            continue
        low = text.lower()
        score = 0.0
        unique_hits = 0
        for term, weight in expanded.items():
            hits = low.count(term)
            if hits > 0:
                unique_hits += 1
                # Sublinear term-frequency cap so one repeated header does not dominate
                score += weight * min(hits, 6)
        # Reward pages matching multiple distinct query terms + slight boost for numerical financial content
        score += unique_hits * 2.5
        if re.search(r"\d+[.,]\d+\s*%", text):
            score += 0.8
        scored.append((score, page_num, text))

    scored.sort(key=lambda x: (-x[0], x[1]))
    selected = [(p, t) for s, p, t in scored[:top_k] if s > 0]
    if not selected:
        # Fallback to first non-empty pages (typically executive summary / highlights)
        selected = [(p, t) for p, t in pages if t][:top_k]
    selected.sort(key=lambda x: x[0])
    return selected


def verify_page_citations(answer_text: str, retrieved_page_nums: List[int]) -> Dict[str, Any]:
    """Verify that every [p. N] citation in the answer maps to a retrieved PDF page."""
    valid_set = set(retrieved_page_nums)
    cited = sorted({int(m.group(1)) for m in PAGE_CITATION_RE.finditer(answer_text)})
    invalid = [p for p in cited if p not in valid_set]
    return {
        "verified": len(invalid) == 0 and len(cited) > 0,
        "cited_pages": cited,
        "invalid_pages": invalid,
    }


def verify_multi_doc_citations(
    answer_text: str,
    retrieved_by_doc: Dict[int, List[int]],
) -> Dict[str, Any]:
    """Verify that every [Doc K, p. N] citation maps to an actual retrieved doc and page."""
    seen: set[Tuple[int, int]] = set()
    cited: List[Dict[str, int]] = []
    invalid: List[Dict[str, int]] = []
    for m in MULTI_CITATION_RE.finditer(answer_text):
        doc_idx = int(m.group(1))
        page_num = int(m.group(2))
        pair = (doc_idx, page_num)
        if pair in seen:
            continue
        seen.add(pair)
        entry = {"doc": doc_idx, "page": page_num}
        valid_pages = set(retrieved_by_doc.get(doc_idx) or [])
        if doc_idx in retrieved_by_doc and page_num in valid_pages:
            cited.append(entry)
        else:
            invalid.append(entry)
    cited.sort(key=lambda x: (x["doc"], x["page"]))
    invalid.sort(key=lambda x: (x["doc"], x["page"]))
    return {
        "verified": len(invalid) == 0 and len(cited) > 0,
        "cited": cited,
        "invalid": invalid,
    }


def _call_gemini_dd(
    company_name: str,
    filename: str,
    selected_pages: List[Tuple[int, str]],
    question: str,
    api_key: str,
    model: str = DEFAULT_GEMINI_MODEL,
) -> str:
    context_blocks = []
    for pnum, text in selected_pages:
        trimmed = text[:4500]
        context_blocks.append(f"=== PAGE {pnum} ===\n{trimmed}")
    context = "\n\n".join(context_blocks)

    prompt = (
        f"You are an M&A due diligence analyst reviewing '{filename}' for {company_name}.\n\n"
        f"USER QUESTION: {question}\n\n"
        "STRICT RULES:\n"
        "1. Answer ONLY using facts from the extracted PDF pages below. Never invent numbers.\n"
        "2. Cite exact page numbers after EVERY factual statement or figure using the format [p. 42] (e.g. [p. 12]).\n"
        "3. Reply in the same language as the user's question (Swedish if asked in Swedish, English if asked in English).\n"
        "4. If the extracted pages do not contain the answer, clearly state what is missing.\n"
        "5. Keep the answer structured with concise bullet points and bold key figures.\n\n"
        f"EXTRACTED FILING PAGES:\n{context}\n"
    )

    endpoint = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
    payload = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {"temperature": 0.15},
    }
    req = urllib.request.Request(
        endpoint,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json", "x-goog-api-key": api_key},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=35) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"Gemini API HTTP {exc.code}: {detail}") from exc

    candidates = data.get("candidates") or []
    if not candidates:
        raise RuntimeError("Gemini API returned no candidates.")
    parts = candidates[0].get("content", {}).get("parts") or []
    text = "".join(p.get("text", "") for p in parts).strip()
    if not text:
        raise RuntimeError("Gemini API returned empty text.")
    return text


def answer_dd_question(
    company_name: str,
    filename: str,
    pages: List[Tuple[int, str]],
    question: str,
    api_key: Optional[str] = None,
    top_k: int = 6,
) -> Dict[str, Any]:
    """Run page-grounded Due Diligence Q&A over an extracted annual/quarterly report."""
    selected = retrieve_relevant_pages(pages, question, top_k=top_k)
    retrieved_nums = [p for p, _ in selected]
    key = api_key or os.environ.get("GEMINI_API_KEY")

    if key:
        answer = _call_gemini_dd(company_name, filename, selected, question, key)
        engine = f"gemini-api ({DEFAULT_GEMINI_MODEL})"
    else:
        # Deterministic excerpt fallback when no API key is configured
        lines = [
            f"Top matching excerpts in **{filename}** (set `GEMINI_API_KEY` in `.env` for AI synthesis):"
        ]
        for pnum, text in selected[:4]:
            snippet = text[:320].replace("\n", " ").strip()
            lines.append(f"- {snippet}... [p. {pnum}]")
        answer = "\n".join(lines)
        engine = "keyword-fallback"

    check = verify_page_citations(answer, retrieved_nums)
    excerpts = [
        {"page": pnum, "snippet": text[:600].strip()}
        for pnum, text in selected
    ]
    return {
        "answer": answer,
        "engine": engine,
        "retrieved_pages": retrieved_nums,
        "cited_pages": check["cited_pages"],
        "invalid_pages": check["invalid_pages"],
        "verified": check["verified"],
        "total_pages": len(pages),
        "excerpts": excerpts,
    }


def _call_gemini_multi_dd(
    company_name: str,
    doc_entries: List[Dict[str, Any]],
    question: str,
    api_key: str,
    model: str = DEFAULT_GEMINI_MODEL,
) -> str:
    blocks: List[str] = []
    for entry in doc_entries:
        doc_idx = entry["doc"]
        fname = entry["filename"]
        rtype = entry["report_type"]
        for pnum, text in entry["selected_pages"]:
            trimmed = text[:2800]
            blocks.append(f"=== [Doc {doc_idx}] {fname} ({rtype}) — PAGE {pnum} ===\n{trimmed}")
    context = "\n\n".join(blocks)

    doc_summary = "\n".join(
        f"- [Doc {e['doc']}] {e['filename']} ({e['report_type']})" for e in doc_entries
    )
    prompt = (
        f"You are an M&A due diligence analyst comparing multiple filings for {company_name}.\n\n"
        f"DOCUMENTS:\n{doc_summary}\n\n"
        f"USER QUESTION: {question}\n\n"
        "STRICT RULES:\n"
        "1. Rely ONLY on the extracted report pages below. Never invent numbers.\n"
        "2. Explicitly compare across the documents and highlight what changed / happened up to the latest report "
        "(growth, margins, risks, balance sheet, goodwill/impairment, outlook/guidance).\n"
        "3. Cite EVERY factual claim or figure with the exact document and page using the format [Doc 1, p. 34] or [Doc 2, p. 8].\n"
        "4. Reply in the same language as the user's question (Swedish if asked in Swedish, English if asked in English).\n"
        "5. Format lists using '- ' Markdown bullets (not '* ') and bold key figures.\n\n"
        f"EXTRACTED FILING PAGES:\n{context}\n"
    )

    endpoint = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
    payload = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {"temperature": 0.15},
    }
    req = urllib.request.Request(
        endpoint,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json", "x-goog-api-key": api_key},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=40) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"Gemini API HTTP {exc.code}: {detail}") from exc

    candidates = data.get("candidates") or []
    if not candidates:
        raise RuntimeError("Gemini API returned no candidates.")
    parts = candidates[0].get("content", {}).get("parts") or []
    text = "".join(p.get("text", "") for p in parts).strip()
    if not text:
        raise RuntimeError("Gemini API returned empty text.")
    return text


def answer_dd_multi_question(
    company_name: str,
    docs: List[Dict[str, Any]],
    question: str,
    api_key: Optional[str] = None,
    top_k_per_doc: int = 4,
) -> Dict[str, Any]:
    """Answer a Due Diligence question across one or multiple saved PDF reports."""
    if not docs:
        raise ValueError("At least one document is required.")

    if len(docs) == 1:
        single = docs[0]
        res = answer_dd_question(
            company_name=company_name,
            filename=single["filename"],
            pages=single["pages"],
            question=question,
            api_key=api_key,
            top_k=6,
        )
        res["mode"] = "single"
        res["doc_map"] = [
            {
                "doc": 1,
                "doc_id": single.get("doc_id", ""),
                "filename": single["filename"],
                "report_type": single.get("report_type", "Financial Report"),
            }
        ]
        return res

    doc_entries: List[Dict[str, Any]] = []
    doc_map: List[Dict[str, Any]] = []
    retrieved_by_doc: Dict[int, List[int]] = {}
    excerpts: List[Dict[str, Any]] = []

    for idx, d in enumerate(docs, start=1):
        selected = retrieve_relevant_pages(d["pages"], question, top_k=top_k_per_doc)
        pnums = [p for p, _ in selected]
        doc_entries.append(
            {
                "doc": idx,
                "doc_id": d.get("doc_id", ""),
                "filename": d["filename"],
                "report_type": d.get("report_type", "Financial Report"),
                "selected_pages": selected,
            }
        )
        doc_map.append(
            {
                "doc": idx,
                "doc_id": d.get("doc_id", ""),
                "filename": d["filename"],
                "report_type": d.get("report_type", "Financial Report"),
            }
        )
        retrieved_by_doc[idx] = pnums
        for pnum, text in selected:
            excerpts.append(
                {
                    "doc": idx,
                    "filename": d["filename"],
                    "page": pnum,
                    "snippet": text[:500].strip(),
                }
            )

    key = api_key or os.environ.get("GEMINI_API_KEY")
    if key:
        answer = _call_gemini_multi_dd(company_name, doc_entries, question, key)
        engine = f"gemini-api ({DEFAULT_GEMINI_MODEL})"
    else:
        lines = [
            f"Top matching excerpts across **{len(docs)} reports** (set `GEMINI_API_KEY` in `.env` for AI comparison):"
        ]
        for entry in doc_entries:
            doc_idx = entry["doc"]
            lines.append(f"\n### Doc {doc_idx}: {entry['filename']} ({entry['report_type']})")
            for pnum, text in entry["selected_pages"][:2]:
                snippet = text[:280].replace("\n", " ").strip()
                lines.append(f"- {snippet}... [Doc {doc_idx}, p. {pnum}]")
        answer = "\n".join(lines)
        engine = "keyword-fallback"

    check = verify_multi_doc_citations(answer, retrieved_by_doc)
    return {
        "mode": "compare",
        "answer": answer,
        "engine": engine,
        "doc_map": doc_map,
        "retrieved_by_doc": retrieved_by_doc,
        "cited": check["cited"],
        "invalid": check["invalid"],
        "verified": check["verified"],
        "excerpts": excerpts,
    }
