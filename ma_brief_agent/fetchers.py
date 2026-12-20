from __future__ import annotations

import json
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from typing import List, Optional

from .models import CompanyDossier, SourceItem

USER_AGENT = "MA-Brief-Agent/1.0 (https://github.com/perpihse/ma-brief-agent)"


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
                    index=0,  # Assigned when assembling the dossier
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

    news_items = fetch_google_news_rss(company_name, max_items=max_news)
    sources.extend(news_items)

    for idx, src in enumerate(sources, start=1):
        src.index = idx

    return CompanyDossier(
        company_name=company_name,
        ticker=ticker,
        sector=sector,
        summary=summary,
        sources=sources,
    )


def build_demo_dossier(
    company_name: str = "Trimble Inc.",
    ticker: str = "TRMB",
    sector: str = "Geospatial & Industrial Technology",
) -> CompanyDossier:
    """Return a realistic offline dossier so the pipeline can be tested without network access."""
    sources = [
        SourceItem(
            index=1,
            source_type="wikipedia",
            title="Trimble Inc.",
            url="https://en.wikipedia.org/wiki/Trimble_Inc.",
            snippet=(
                "Trimble Inc. is an American software, hardware, and services technology company "
                "serving construction, agriculture, geospatial, and transportation industries with "
                "positioning, modeling, and connectivity solutions."
            ),
        ),
        SourceItem(
            index=2,
            source_type="news",
            title="Trimble Expands Cloud-Connected Positioning Portfolio for Infrastructure Workflows",
            url="https://example.com/news/trimble-cloud-positioning",
            snippet="Trimble announced new cloud-connected GNSS and reality-capture software integrations.",
            published_at="Mon, 07 Dec 2026 09:00:00 GMT",
        ),
        SourceItem(
            index=3,
            source_type="news",
            title="Trimble Reports Recurring Software Revenue Growth Amid Portfolio Streamlining",
            url="https://example.com/news/trimble-recurring-revenue",
            snippet="Management highlighted continued shift toward SaaS subscriptions and divestiture of non-core units.",
            published_at="Thu, 19 Nov 2026 14:30:00 GMT",
        ),
    ]
    return CompanyDossier(
        company_name=company_name,
        ticker=ticker,
        sector=sector,
        summary=sources[0].snippet,
        sources=sources,
    )
