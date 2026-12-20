from __future__ import annotations

import json
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from typing import Dict, List, Optional, Tuple

from .models import CompanyDossier, FinancialSnapshot, SourceItem

USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) MA-Brief-Agent/1.2"

_FALLBACK_COMPANIES: List[Dict[str, str]] = [
    {"company": "Hexagon AB", "ticker": "HEXA-B.ST", "sector": "Measurement & Digital Reality", "exchange": "STO"},
    {"company": "Mycronic", "ticker": "MYCR.ST", "sector": "High-Precision Production Equipment", "exchange": "STO"},
    {"company": "HMS Networks", "ticker": "HMS.ST", "sector": "Industrial ICT & Automation", "exchange": "STO"},
    {"company": "Addnode Group", "ticker": "ANOD-B.ST", "sector": "Digital Solutions & CAD/PLM Software", "exchange": "STO"},
    {"company": "Lagercrantz Group", "ticker": "LAGR-B.ST", "sector": "Niche Industrial Tech", "exchange": "STO"},
    {"company": "Indutrade", "ticker": "INDT.ST", "sector": "Industrial Technology", "exchange": "STO"},
    {"company": "Atlas Copco", "ticker": "ATCO-A.ST", "sector": "Industrial Machinery", "exchange": "STO"},
    {"company": "Sandvik", "ticker": "SAND.ST", "sector": "Mining & Machining Solutions", "exchange": "STO"},
    {"company": "ABB", "ticker": "ABB.ST", "sector": "Electrification & Automation", "exchange": "STO"},
    {"company": "Volvo", "ticker": "VOLV-B.ST", "sector": "Commercial Vehicles & Industrial", "exchange": "STO"},
    {"company": "Assa Abloy", "ticker": "ASSA-B.ST", "sector": "Access Solutions", "exchange": "STO"},
    {"company": "Epiroc", "ticker": "EPI-A.ST", "sector": "Mining & Infrastructure Equipment", "exchange": "STO"},
    {"company": "Alfa Laval", "ticker": "ALFA.ST", "sector": "Heat Transfer & Separation", "exchange": "STO"},
    {"company": "Saab", "ticker": "SAAB-B.ST", "sector": "Aerospace & Defense", "exchange": "STO"},
    {"company": "Ericsson", "ticker": "ERIC-B.ST", "sector": "Telecommunications", "exchange": "STO"},
    {"company": "Lifco", "ticker": "LIFCO-B.ST", "sector": "Industrial Serial Acquirer", "exchange": "STO"},
    {"company": "Addtech", "ticker": "ADDT-B.ST", "sector": "Technical Solutions", "exchange": "STO"},
    {"company": "Sweco", "ticker": "SWEC-B.ST", "sector": "Engineering & Architecture Consultancy", "exchange": "STO"},
    {"company": "Trimble Inc.", "ticker": "TRMB", "sector": "Geospatial & Industrial Technology", "exchange": "NMS"},
    {"company": "Topcon Corporation", "ticker": "7732.T", "sector": "Positioning & Optical Systems", "exchange": "TYO"},
    {"company": "FARO Technologies", "ticker": "FARO", "sector": "3D Measurement & Reality Capture", "exchange": "NMS"},
    {"company": "Renishaw plc", "ticker": "RSW.L", "sector": "Precision Metrology", "exchange": "LSE"},
    {"company": "Bentley Systems", "ticker": "BSY", "sector": "Infrastructure & Digital Twin Software", "exchange": "NMS"},
]


def search_companies(query: str, max_results: int = 8) -> List[Dict[str, str]]:
    """Search public companies by name or ticker via Yahoo Finance Search API with local fallback."""
    q = (query or "").strip()
    if not q:
        return _FALLBACK_COMPANIES[:max_results]

    ql = q.lower()
    local_matches = [
        item
        for item in _FALLBACK_COMPANIES
        if ql in item["company"].lower() or ql in item["ticker"].lower()
    ]

    remote_matches: List[Dict[str, str]] = []
    try:
        encoded = urllib.parse.quote(q)
        url = f"https://query1.finance.yahoo.com/v1/finance/search?q={encoded}&quotesCount={max_results}&newsCount=0"
        raw = _http_get(url, timeout=6, retries=0)
        data = json.loads(raw.decode("utf-8"))
        for quote in data.get("quotes") or []:
            if quote.get("quoteType") not in ("EQUITY", None):
                continue
            symbol = (quote.get("symbol") or "").strip()
            name = (quote.get("longname") or quote.get("shortname") or symbol).strip()
            if not symbol or not name:
                continue
            remote_matches.append(
                {
                    "company": name,
                    "ticker": symbol,
                    "sector": (quote.get("sectorDisp") or quote.get("industryDisp") or "Public Equity").strip(),
                    "exchange": (quote.get("exchDisp") or quote.get("exchange") or "").strip(),
                }
            )
    except Exception:
        pass

    seen = set()
    merged: List[Dict[str, str]] = []
    # Prioritize local Nordic/curated matches first, then live Yahoo results
    for item in local_matches + remote_matches:
        key = item["ticker"].upper()
        if key in seen:
            continue
        seen.add(key)
        merged.append(item)
        if len(merged) >= max_results:
            break
    return merged


def _http_get(url: str, timeout: int = 12, retries: int = 2) -> bytes:
    """Perform an HTTP GET request with simple retry and backoff."""
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    last_err: Optional[Exception] = None
    for attempt in range(retries + 1):
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return resp.read()
        except (urllib.error.URLError, TimeoutError) as exc:
            last_err = exc
            if attempt < retries:
                time.sleep(0.8 * (attempt + 1))
    raise RuntimeError(f"Failed to fetch {url}: {last_err}")


def fetch_wikipedia_summary(company_name: str) -> Optional[SourceItem]:
    """Fetch a concise company overview from the Wikipedia REST API."""
    slug = urllib.parse.quote(company_name.replace(" ", "_"))
    url = f"https://en.wikipedia.org/api/rest_v1/page/summary/{slug}"
    try:
        raw = _http_get(url)
        data = json.loads(raw.decode("utf-8"))
        extract = (data.get("extract") or "").strip()
        page_url = (
            data.get("content_urls", {}).get("desktop", {}).get("page")
            or f"https://en.wikipedia.org/wiki/{slug}"
        )
        if not extract:
            return None
        return SourceItem(
            index=1,
            source_type="wikipedia",
            title=data.get("title") or company_name,
            url=page_url,
            snippet=extract,
        )
    except Exception:
        return None


def fetch_yahoo_financials(ticker: str) -> Tuple[Optional[FinancialSnapshot], Optional[SourceItem]]:
    """Fetch 1-year public market data (price, 1Y return, 52W range, sparkline) via Yahoo Finance."""
    if not ticker:
        return None, None
    encoded = urllib.parse.quote(ticker.strip())
    url = f"https://query1.finance.yahoo.com/v8/finance/chart/{encoded}?interval=1wk&range=1y"
    try:
        raw = _http_get(url)
        data = json.loads(raw.decode("utf-8"))
        results = data.get("chart", {}).get("result") or []
        if not results:
            return None, None

        res = results[0]
        meta = res.get("meta") or {}
        closes_raw = (res.get("indicators", {}).get("quote") or [{}])[0].get("close") or []
        closes = [round(float(c), 2) for c in closes_raw if c is not None]

        price = meta.get("regularMarketPrice")
        if price is None and closes:
            price = closes[-1]
        if price is None:
            return None, None
        price = round(float(price), 2)

        currency = meta.get("currency") or "SEK"
        exchange = meta.get("exchangeName") or meta.get("fullExchangeName")
        w52_high = meta.get("fiftyTwoWeekHigh")
        w52_low = meta.get("fiftyTwoWeekLow")
        if w52_high is None and closes:
            w52_high = max(closes)
        if w52_low is None and closes:
            w52_low = min(closes)

        return_1y = None
        if len(closes) >= 2 and closes[0] > 0:
            return_1y = round(((price - closes[0]) / closes[0]) * 100.0, 1)

        snap = FinancialSnapshot(
            ticker=ticker,
            currency=currency,
            price=price,
            return_1y_pct=return_1y,
            week52_high=round(float(w52_high), 2) if w52_high is not None else None,
            week52_low=round(float(w52_low), 2) if w52_low is not None else None,
            exchange=exchange,
            sparkline=closes[-26:],  # Last ~6 months / weekly points for crisp chart
        )
        ret_str = f"{return_1y:+.1f}%" if return_1y is not None else "N/A"
        range_str = (
            f"{snap.week52_low}–{snap.week52_high} {currency}"
            if snap.week52_low is not None and snap.week52_high is not None
            else "N/A"
        )
        src = SourceItem(
            index=0,
            source_type="market_data",
            title=f"Yahoo Finance Market Data ({ticker})",
            url=f"https://finance.yahoo.com/quote/{encoded}",
            snippet=(
                f"Latest share price: {price} {currency} ({exchange or 'Public Exchange'}); "
                f"1Y price return: {ret_str}; 52-week range: {range_str}."
            ),
        )
        return snap, src
    except Exception:
        return None, None


def fetch_google_news_rss(company_name: str, max_items: int = 5) -> List[SourceItem]:
    """Fetch recent news articles for a company via Google News RSS."""
    query = urllib.parse.quote(f'"{company_name}" (acquisition OR strategy OR earnings OR product)')
    url = f"https://news.google.com/rss/search?q={query}&hl=en-US&gl=US&ceid=US:en"
    try:
        raw = _http_get(url)
        root = ET.fromstring(raw)
        items: List[SourceItem] = []
        for item_el in root.findall(".//item")[:max_items]:
            title = (item_el.findtext("title") or "").strip()
            link = (item_el.findtext("link") or "").strip()
            pub_date = (item_el.findtext("pubDate") or "").strip() or None
            if not title or not link:
                continue
            items.append(
                SourceItem(
                    index=0,
                    source_type="news",
                    title=title,
                    url=link,
                    snippet=title,
                    published_at=pub_date,
                )
            )
        return items
    except Exception:
        return []


def build_company_dossier(
    company_name: str,
    ticker: Optional[str] = None,
    sector: Optional[str] = None,
    max_news: int = 5,
) -> CompanyDossier:
    """Collect and index all external sources for a target company."""
    sources: List[SourceItem] = []
    wiki = fetch_wikipedia_summary(company_name)
    summary = ""
    if wiki:
        sources.append(wiki)
        summary = wiki.snippet

    financials, market_src = fetch_yahoo_financials(ticker) if ticker else (None, None)
    if market_src:
        sources.append(market_src)

    news_items = fetch_google_news_rss(company_name, max_items=max_news)
    sources.extend(news_items)

    for idx, src in enumerate(sources, start=1):
        src.index = idx

    return CompanyDossier(
        company_name=company_name,
        ticker=ticker,
        sector=sector,
        summary=summary,
        financials=financials,
        sources=sources,
    )


def build_demo_dossier(
    company_name: str = "Mycronic",
    ticker: str = "MYCR.ST",
    sector: str = "High-Precision Production Equipment",
) -> CompanyDossier:
    """Return a realistic offline dossier so the pipeline can be tested without network access."""
    financials = FinancialSnapshot(
        ticker=ticker,
        currency="SEK",
        price=384.5,
        return_1y_pct=18.4,
        week52_high=412.0,
        week52_low=308.0,
        exchange="STO",
        sparkline=[325, 330, 342, 338, 351, 360, 355, 370, 378, 369, 381, 384.5],
    )
    sources = [
        SourceItem(
            index=1,
            source_type="wikipedia",
            title="Mycronic",
            url="https://en.wikipedia.org/wiki/Mycronic",
            snippet=(
                "Mycronic AB is a Swedish high-tech company headquartered in Täby, developing "
                "high-precision mask writers, surface-mount equipment, and inspection systems "
                "for the global electronics industry."
            ),
        ),
        SourceItem(
            index=2,
            source_type="market_data",
            title=f"Yahoo Finance Market Data ({ticker})",
            url=f"https://finance.yahoo.com/quote/{ticker}",
            snippet="Latest share price: 384.5 SEK (STO); 1Y price return: +18.4%; 52-week range: 308.0–412.0 SEK.",
        ),
        SourceItem(
            index=3,
            source_type="news",
            title="Mycronic Receives Order for Precision Pattern Generator from Asian Display Customer",
            url="https://example.com/news/mycronic-order",
            snippet="Mycronic announced a new multi-million USD pattern generator order scheduled for delivery in 2027.",
            published_at="Mon, 07 Dec 2026 09:00:00 GMT",
        ),
    ]
    return CompanyDossier(
        company_name=company_name,
        ticker=ticker,
        sector=sector,
        summary=sources[0].snippet,
        financials=financials,
        sources=sources,
    )
