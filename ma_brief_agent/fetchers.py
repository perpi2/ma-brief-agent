from __future__ import annotations

import http.cookiejar
import json
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

from .models import CompanyDossier, FinancialSnapshot, SourceItem

USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36"

_EXCHANGE_LABELS: Dict[str, str] = {
    "STO": "Nasdaq Stockholm",
    "ST": "Nasdaq Stockholm",
    "NMS": "NASDAQ (US)",
    "NGM": "NASDAQ (US)",
    "NCM": "NASDAQ (US)",
    "NYQ": "NYSE (US)",
    "NYSE": "NYSE (US)",
    "LSE": "London Stock Exchange",
    "TYO": "Tokyo Stock Exchange",
    "GER": "XETRA (Germany)",
    "CPH": "Nasdaq Copenhagen",
    "HEL": "Nasdaq Helsinki",
    "OSL": "Oslo Børs",
    "PAR": "Euronext Paris",
}

_FALLBACK_COMPANIES: List[Dict[str, str]] = [
    {"company": "Hexagon AB", "ticker": "HEXA-B.ST", "sector": "Measurement & Digital Reality", "exchange": "Nasdaq Stockholm • Large Cap"},
    {"company": "Mycronic", "ticker": "MYCR.ST", "sector": "High-Precision Production Equipment", "exchange": "Nasdaq Stockholm • Large Cap"},
    {"company": "HMS Networks", "ticker": "HMS.ST", "sector": "Industrial ICT & Automation", "exchange": "Nasdaq Stockholm • Large Cap"},
    {"company": "Addnode Group", "ticker": "ANOD-B.ST", "sector": "Digital Solutions & CAD/PLM Software", "exchange": "Nasdaq Stockholm • Large Cap"},
    {"company": "Lagercrantz Group", "ticker": "LAGR-B.ST", "sector": "Niche Industrial Tech", "exchange": "Nasdaq Stockholm • Large Cap"},
    {"company": "Indutrade", "ticker": "INDT.ST", "sector": "Industrial Technology", "exchange": "Nasdaq Stockholm • Large Cap"},
    {"company": "Atlas Copco", "ticker": "ATCO-A.ST", "sector": "Industrial Machinery", "exchange": "Nasdaq Stockholm • Large Cap"},
    {"company": "Sandvik", "ticker": "SAND.ST", "sector": "Mining & Machining Solutions", "exchange": "Nasdaq Stockholm • Large Cap"},
    {"company": "ABB", "ticker": "ABB.ST", "sector": "Electrification & Automation", "exchange": "Nasdaq Stockholm • Large Cap"},
    {"company": "Volvo", "ticker": "VOLV-B.ST", "sector": "Commercial Vehicles & Industrial", "exchange": "Nasdaq Stockholm • Large Cap"},
    {"company": "Assa Abloy", "ticker": "ASSA-B.ST", "sector": "Access Solutions", "exchange": "Nasdaq Stockholm • Large Cap"},
    {"company": "Epiroc", "ticker": "EPI-A.ST", "sector": "Mining & Infrastructure Equipment", "exchange": "Nasdaq Stockholm • Large Cap"},
    {"company": "Alfa Laval", "ticker": "ALFA.ST", "sector": "Heat Transfer & Separation", "exchange": "Nasdaq Stockholm • Large Cap"},
    {"company": "Saab", "ticker": "SAAB-B.ST", "sector": "Aerospace & Defense", "exchange": "Nasdaq Stockholm • Large Cap"},
    {"company": "Ericsson", "ticker": "ERIC-B.ST", "sector": "Telecommunications", "exchange": "Nasdaq Stockholm • Large Cap"},
    {"company": "Lifco", "ticker": "LIFCO-B.ST", "sector": "Industrial Serial Acquirer", "exchange": "Nasdaq Stockholm • Large Cap"},
    {"company": "Addtech", "ticker": "ADDT-B.ST", "sector": "Technical Solutions", "exchange": "Nasdaq Stockholm • Large Cap"},
    {"company": "Sweco", "ticker": "SWEC-B.ST", "sector": "Engineering & Architecture Consultancy", "exchange": "Nasdaq Stockholm • Large Cap"},
    {"company": "NCAB Group", "ticker": "NCAB.ST", "sector": "PCB Solutions & Electronics", "exchange": "Nasdaq Stockholm • Mid Cap"},
    {"company": "Beijer Alma", "ticker": "BEIA-B.ST", "sector": "Industrial Components", "exchange": "Nasdaq Stockholm • Mid Cap"},
    {"company": "Bufab", "ticker": "BUFAB.ST", "sector": "C-Parts Supply Chain", "exchange": "Nasdaq Stockholm • Large Cap"},
    {"company": "Trimble Inc.", "ticker": "TRMB", "sector": "Geospatial & Industrial Technology", "exchange": "NASDAQ (US) • Large Cap"},
    {"company": "Topcon Corporation", "ticker": "7732.T", "sector": "Positioning & Optical Systems", "exchange": "Tokyo Stock Exchange"},
    {"company": "FARO Technologies", "ticker": "FARO", "sector": "3D Measurement & Reality Capture", "exchange": "NASDAQ (US) • Small Cap"},
    {"company": "Renishaw plc", "ticker": "RSW.L", "sector": "Precision Metrology", "exchange": "London Stock Exchange • FTSE 250"},
    {"company": "Bentley Systems", "ticker": "BSY", "sector": "Infrastructure & Digital Twin Software", "exchange": "NASDAQ (US) • Large Cap"},
]

_YAHOO_SESSION: Dict[str, Any] = {"opener": None, "crumb": None, "ts": 0.0}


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


def _get_yahoo_crumb_opener() -> Tuple[Optional[urllib.request.OpenerDirector], Optional[str]]:
    """Obtain and cache a Yahoo Finance session cookie + crumb for quoteSummary fundamentals."""
    now = time.time()
    if _YAHOO_SESSION["opener"] and _YAHOO_SESSION["crumb"] and (now - _YAHOO_SESSION["ts"] < 1800):
        return _YAHOO_SESSION["opener"], _YAHOO_SESSION["crumb"]

    try:
        jar = http.cookiejar.CookieJar()
        opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))
        opener.addheaders = [("User-Agent", USER_AGENT), ("Accept", "*/*")]
        try:
            opener.open("https://fc.yahoo.com", timeout=8)
        except urllib.error.HTTPError:
            pass  # fc.yahoo.com intentionally returns 404 while setting the consent/session cookie
        with opener.open("https://query1.finance.yahoo.com/v1/test/getcrumb", timeout=8) as resp:
            crumb = resp.read().decode("utf-8").strip()
        if crumb:
            _YAHOO_SESSION.update({"opener": opener, "crumb": crumb, "ts": now})
            return opener, crumb
    except Exception:
        pass
    return None, None


def _fmt_money(val: Optional[float], currency: str) -> Optional[str]:
    if val is None:
        return None
    abs_v = abs(val)
    if abs_v >= 1e12:
        return f"{val / 1e12:.2f}T {currency}"
    if abs_v >= 1e9:
        return f"{val / 1e9:.2f}B {currency}"
    if abs_v >= 1e6:
        return f"{val / 1e6:.1f}M {currency}"
    return f"{val:,.0f} {currency}"


def _format_exchange(raw_exch: str, symbol: str) -> str:
    code = (raw_exch or "").strip().upper()
    if symbol.upper().endswith(".ST"):
        return "Nasdaq Stockholm"
    if code in _EXCHANGE_LABELS:
        return _EXCHANGE_LABELS[code]
    return raw_exch.strip() or "Public Exchange"


def search_companies(query: str, max_results: int = 8) -> List[Dict[str, str]]:
    """Search public companies by name or ticker via Yahoo Finance Search API with local fallback."""
    q = (query or "").strip()
    if not q:
        return _FALLBACK_COMPANIES[:max_results]

    ql = q.lower()
    local_matches = [
        item
        for item in _FALLBACK_COMPANIES
        if ql in item["company"].lower()
        or ql in item["ticker"].lower()
        or ql in item["exchange"].lower()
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
            exch_raw = (quote.get("exchDisp") or quote.get("exchange") or "").strip()
            remote_matches.append(
                {
                    "company": name,
                    "ticker": symbol,
                    "sector": (quote.get("sectorDisp") or quote.get("industryDisp") or "Public Equity").strip(),
                    "exchange": _format_exchange(exch_raw, symbol),
                }
            )
    except Exception:
        pass

    seen = set()
    merged: List[Dict[str, str]] = []
    for item in local_matches + remote_matches:
        key = item["ticker"].upper()
        if key in seen:
            continue
        seen.add(key)
        merged.append(item)
        if len(merged) >= max_results:
            break
    return merged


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


def _fetch_yahoo_fundamentals(ticker: str) -> Dict[str, Any]:
    """Fetch Market Cap, Revenue, EBITDA, EBITDA Margin, and EV/EBITDA via Yahoo quoteSummary."""
    opener, crumb = _get_yahoo_crumb_opener()
    if not opener or not crumb:
        return {}
    encoded = urllib.parse.quote(ticker.strip())
    crumb_q = urllib.parse.quote(crumb)
    url = (
        f"https://query2.finance.yahoo.com/v10/finance/quoteSummary/{encoded}"
        f"?modules=financialData,defaultKeyStatistics,summaryDetail,price&crumb={crumb_q}"
    )
    try:
        with opener.open(url, timeout=10) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        result = (data.get("quoteSummary", {}).get("result") or [None])[0]
        if not result:
            return {}
        fin = result.get("financialData") or {}
        stats = result.get("defaultKeyStatistics") or {}
        price_mod = result.get("price") or {}

        def _raw(d: Dict[str, Any], key: str) -> Optional[float]:
            v = d.get(key)
            if isinstance(v, dict):
                v = v.get("raw")
            return float(v) if isinstance(v, (int, float)) else None

        fin_ccy = fin.get("financialCurrency") or price_mod.get("currency") or "SEK"
        mcap_ccy = price_mod.get("currency") or fin_ccy
        mcap = _raw(price_mod, "marketCap")
        rev = _raw(fin, "totalRevenue")
        ebitda = _raw(fin, "ebitda")
        ebitda_margin = _raw(fin, "ebitdaMargins")
        ev_ebitda = _raw(stats, "enterpriseToEbitda")

        return {
            "market_cap": _fmt_money(mcap, mcap_ccy),
            "revenue": _fmt_money(rev, fin_ccy),
            "ebitda": _fmt_money(ebitda, fin_ccy),
            "ebitda_margin_pct": round(ebitda_margin * 100.0, 1) if ebitda_margin is not None else None,
            "ev_to_ebitda": round(ev_ebitda, 1) if ev_ebitda is not None else None,
        }
    except Exception:
        return {}


def fetch_yahoo_financials(ticker: str) -> Tuple[Optional[FinancialSnapshot], Optional[SourceItem]]:
    """Fetch 1-year public market data + fundamentals (Revenue, EBITDA, Market Cap) via Yahoo Finance."""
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
        timestamps = res.get("timestamp") or []
        closes_raw = (res.get("indicators", {}).get("quote") or [{}])[0].get("close") or []

        paired: List[Tuple[str, float]] = []
        for ts, c in zip(timestamps, closes_raw):
            if c is None:
                continue
            dt_str = datetime.fromtimestamp(int(ts), tz=timezone.utc).strftime("%b %y")
            paired.append((dt_str, round(float(c), 2)))

        closes = [p[1] for p in paired]
        price = meta.get("regularMarketPrice")
        if price is None and closes:
            price = closes[-1]
        if price is None:
            return None, None
        price = round(float(price), 2)

        currency = meta.get("currency") or "SEK"
        exchange = _format_exchange(meta.get("exchangeName") or "", ticker)
        w52_high = meta.get("fiftyTwoWeekHigh")
        w52_low = meta.get("fiftyTwoWeekLow")
        if w52_high is None and closes:
            w52_high = max(closes)
        if w52_low is None and closes:
            w52_low = min(closes)

        return_1y = None
        if len(closes) >= 2 and closes[0] > 0:
            return_1y = round(((price - closes[0]) / closes[0]) * 100.0, 1)

        recent = paired[-26:]
        fundamentals = _fetch_yahoo_fundamentals(ticker)

        snap = FinancialSnapshot(
            ticker=ticker,
            currency=currency,
            price=price,
            return_1y_pct=return_1y,
            week52_high=round(float(w52_high), 2) if w52_high is not None else None,
            week52_low=round(float(w52_low), 2) if w52_low is not None else None,
            exchange=exchange,
            market_cap=fundamentals.get("market_cap"),
            revenue=fundamentals.get("revenue"),
            ebitda=fundamentals.get("ebitda"),
            ebitda_margin_pct=fundamentals.get("ebitda_margin_pct"),
            ev_to_ebitda=fundamentals.get("ev_to_ebitda"),
            sparkline=[p[1] for p in recent],
            sparkline_dates=[p[0] for p in recent],
        )

        ret_str = f"{return_1y:+.1f}%" if return_1y is not None else "N/A"
        range_str = (
            f"{snap.week52_low}–{snap.week52_high} {currency}"
            if snap.week52_low is not None and snap.week52_high is not None
            else "N/A"
        )
        parts = [
            f"Latest share price: {price} {currency} ({exchange})",
            f"1Y price return: {ret_str}",
            f"52-week range: {range_str}",
        ]
        if snap.market_cap:
            parts.append(f"Market Cap: {snap.market_cap}")
        if snap.revenue:
            parts.append(f"TTM Revenue: {snap.revenue}")
        if snap.ebitda:
            margin_note = f" ({snap.ebitda_margin_pct:.1f}% margin)" if snap.ebitda_margin_pct is not None else ""
            parts.append(f"TTM EBITDA: {snap.ebitda}{margin_note}")
        if snap.ev_to_ebitda is not None:
            parts.append(f"EV/EBITDA: {snap.ev_to_ebitda:.1f}x")

        src = SourceItem(
            index=0,
            source_type="market_data",
            title=f"Yahoo Finance Market & Fundamental Data ({ticker})",
            url=f"https://finance.yahoo.com/quote/{encoded}/financials",
            snippet="; ".join(parts) + ".",
        )
        return snap, src
    except Exception:
        return None, None


def fetch_latest_report_link(company_name: str, ticker: Optional[str] = None) -> Tuple[Optional[str], Optional[str]]:
    """Find a direct link to the company's latest quarterly/annual report or financials page."""
    query = urllib.parse.quote(
        f'"{company_name}" ("interim report" OR "annual report" OR "Q3" OR "Q4" OR "delårsrapport" OR "bokslutskommuniké")'
    )
    url = f"https://news.google.com/rss/search?q={query}&hl=en-US&gl=US&ceid=US:en"
    try:
        raw = _http_get(url, timeout=8, retries=0)
        root = ET.fromstring(raw)
        first = root.find(".//item")
        if first is not None:
            title = (first.findtext("title") or "").strip()
            link = (first.findtext("link") or "").strip()
            if title and link:
                return title, link
    except Exception:
        pass
    if ticker:
        encoded = urllib.parse.quote(ticker.strip())
        return f"Yahoo Finance Financials ({ticker})", f"https://finance.yahoo.com/quote/{encoded}/financials"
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

    report_title, report_url = fetch_latest_report_link(company_name, ticker)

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
        latest_report_title=report_title,
        latest_report_url=report_url,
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
        exchange="Nasdaq Stockholm",
        market_cap="37.6B SEK",
        revenue="6.8B SEK",
        ebitda="2.1B SEK",
        ebitda_margin_pct=30.9,
        ev_to_ebitda=16.8,
        sparkline=[325, 330, 342, 338, 351, 360, 355, 370, 378, 369, 381, 384.5],
        sparkline_dates=["Jul 26", "Jul 26", "Aug 26", "Aug 26", "Sep 26", "Sep 26", "Oct 26", "Oct 26", "Nov 26", "Nov 26", "Dec 26", "Dec 26"],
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
            title=f"Yahoo Finance Market & Fundamental Data ({ticker})",
            url=f"https://finance.yahoo.com/quote/{ticker}/financials",
            snippet=(
                "Latest share price: 384.5 SEK (Nasdaq Stockholm); 1Y price return: +18.4%; "
                "52-week range: 308.0–412.0 SEK; Market Cap: 37.6B SEK; TTM Revenue: 6.8B SEK; "
                "TTM EBITDA: 2.1B SEK (30.9% margin); EV/EBITDA: 16.8x."
            ),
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
        latest_report_title="Mycronic Q3 2026 Interim Report",
        latest_report_url=f"https://finance.yahoo.com/quote/{ticker}/financials",
        sources=sources,
    )
