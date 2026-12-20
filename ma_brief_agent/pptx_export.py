from __future__ import annotations

import io
import re
from datetime import datetime, timezone
from typing import Any, Dict, List


def _clean_md_line(line: str) -> str:
    s = line.strip()
    s = re.sub(r"\[([^\]]+)\]\((https?:\/\/[^\s)]+)\)", r"\1", s)
    s = s.replace("**", "").replace("`", "")
    s = re.sub(r"^\-\s+", "", s)
    return s.strip()


def _extract_section_bullets(md: str, heading_keyword: str, max_items: int = 3, max_chars: int = 210) -> List[str]:
    lines = (md or "").splitlines()
    capture = False
    out: List[str] = []
    for raw in lines:
        line = raw.strip()
        if line.startswith("## "):
            capture = heading_keyword.lower() in line.lower()
            continue
        if not capture or not line or line == "---" or line.startswith("### "):
            continue
        cleaned = _clean_md_line(line)
        if not cleaned:
            continue
        if len(cleaned) > max_chars:
            cleaned = cleaned[: max_chars - 3].rstrip() + "..."
        out.append(cleaned)
        if len(out) >= max_items:
            break
    return out


def build_tear_sheet_pptx(item: Dict[str, Any]) -> bytes:
    """Generate an executive 1-slide (16:9) PowerPoint Company Tear Sheet with native chart & KPIs."""
    try:
        from pptx import Presentation
        from pptx.chart.data import CategoryChartData
        from pptx.dml.color import RGBColor
        from pptx.enum.chart import XL_CHART_TYPE
        from pptx.enum.shapes import MSO_SHAPE
        from pptx.enum.text import PP_ALIGN
        from pptx.util import Inches, Pt
    except ImportError as exc:
        raise RuntimeError(
            "Missing dependency 'python-pptx'. Install it with: pip install -r requirements.txt"
        ) from exc

    NAVY = RGBColor(11, 31, 51)
    BLUE = RGBColor(2, 132, 199)
    DARK_TEXT = RGBColor(15, 23, 42)
    MUTED = RGBColor(100, 116, 139)
    LIGHT_BG = RGBColor(244, 246, 249)
    BORDER = RGBColor(220, 227, 236)
    GREEN = RGBColor(21, 128, 61)
    RED = RGBColor(185, 28, 28)
    WHITE = RGBColor(255, 255, 255)

    prs = Presentation()
    prs.slide_width = Inches(13.333)
    prs.slide_height = Inches(7.5)
    slide = prs.slides.add_slide(prs.slide_layouts[6])  # Blank layout

    company = item.get("company_name") or "Target Company"
    ticker = item.get("ticker") or "Private"
    exchange = item.get("exchange") or ""
    sector = item.get("sector") or "Industrial Technology"
    status = item.get("verification_status") or "PASS"
    rev_obj = item.get("review") or {}
    rev_status = rev_obj.get("status") or "PENDING"

    # ==================== TOP NAVY BANNER ====================
    banner = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(0), Inches(0), Inches(13.333), Inches(0.95))
    banner.fill.solid()
    banner.fill.fore_color.rgb = NAVY
    banner.line.fill.background()

    title_box = slide.shapes.add_textbox(Inches(0.45), Inches(0.14), Inches(9.2), Inches(0.45))
    tf = title_box.text_frame
    tf.word_wrap = True
    p = tf.paragraphs[0]
    p.text = f"M&A Target Tear Sheet: {company}"
    p.font.name = "Calibri"
    p.font.size = Pt(22)
    p.font.bold = True
    p.font.color.rgb = WHITE

    sub_box = slide.shapes.add_textbox(Inches(0.45), Inches(0.56), Inches(9.2), Inches(0.3))
    stf = sub_box.text_frame
    sp = stf.paragraphs[0]
    exch_part = f" ({exchange})" if exchange else ""
    sp.text = f"{ticker}{exch_part}  |  {sector}"
    sp.font.name = "Calibri"
    sp.font.size = Pt(11.5)
    sp.font.color.rgb = RGBColor(203, 213, 225)

    # Status pill on top right
    badge_text = "HUMAN APPROVED" if rev_status == "APPROVED" else f"CITATION GATE: {status}"
    badge_color = GREEN if (rev_status == "APPROVED" or status == "PASS") else RED
    badge = slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(10.35), Inches(0.24), Inches(2.55), Inches(0.45))
    badge.fill.solid()
    badge.fill.fore_color.rgb = badge_color
    badge.line.fill.background()
    btf = badge.text_frame
    btf.word_wrap = False
    bp = btf.paragraphs[0]
    bp.alignment = PP_ALIGN.CENTER
    bp.text = badge_text
    bp.font.name = "Calibri"
    bp.font.size = Pt(10.5)
    bp.font.bold = True
    bp.font.color.rgb = WHITE

    # ==================== LEFT COLUMN: 6 KPI CARDS ====================
    ret_raw = item.get("return_1y_pct")
    ret_val = float(ret_raw) if ret_raw not in ("", None) else None
    ret_text = f"{ret_val:+.1f}%" if ret_val is not None else "N/A"
    ret_color = GREEN if (ret_val is not None and ret_val >= 0) else (RED if ret_val is not None else NAVY)

    price_text = f"{item.get('price')} {item.get('currency', '')}".strip() if item.get("price") else "N/A"
    ebitda_val = item.get("ebitda") or "N/A"
    if item.get("ebitda") and item.get("ebitda_margin_pct") is not None:
        ebitda_val = f"{item['ebitda']} ({item['ebitda_margin_pct']}%)"
    ev_text = f"{item['ev_to_ebitda']}x" if item.get("ev_to_ebitda") is not None else "N/A"

    kpis = [
        ("SHARE PRICE", price_text, NAVY),
        ("1Y SHARE RETURN", ret_text, ret_color),
        ("MARKET CAP", item.get("market_cap") or "N/A", NAVY),
        ("TTM REVENUE", item.get("revenue") or "N/A", NAVY),
        ("TTM EBITDA (MARGIN)", ebitda_val, NAVY),
        ("EV / EBITDA", ev_text, NAVY),
    ]

    card_w, card_h = Inches(1.88), Inches(0.9)
    gap_x, gap_y = Inches(0.14), Inches(0.14)
    start_x, start_y = Inches(0.45), Inches(1.18)

    for idx, (label, value, color) in enumerate(kpis):
        col = idx % 3
        row = idx // 3
        left = start_x + col * (card_w + gap_x)
        top = start_y + row * (card_h + gap_y)

        box = slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, left, top, card_w, card_h)
        box.fill.solid()
        box.fill.fore_color.rgb = LIGHT_BG
        box.line.color.rgb = BORDER
        box.line.width = Pt(1)

        tb = slide.shapes.add_textbox(left + Inches(0.1), top + Inches(0.08), card_w - Inches(0.2), card_h - Inches(0.12))
        ktf = tb.text_frame
        ktf.word_wrap = True
        p1 = ktf.paragraphs[0]
        p1.text = label
        p1.font.name = "Calibri"
        p1.font.size = Pt(8.5)
        p1.font.bold = True
        p1.font.color.rgb = MUTED

        p2 = ktf.add_paragraph()
        p2.text = str(value)
        p2.font.name = "Calibri"
        p2.font.size = Pt(13.5 if len(str(value)) <= 13 else 11.5)
        p2.font.bold = True
        p2.font.color.rgb = color
        p2.space_before = Pt(4)

    # ==================== LEFT COLUMN BOTTOM: NATIVE SHARE PRICE CHART ====================
    spark = item.get("sparkline") or []
    dates = item.get("sparkline_dates") or [f"W{i + 1}" for i in range(len(spark))]
    chart_top = Inches(3.25)
    chart_w, chart_h = Inches(5.92), Inches(3.6)

    if len(spark) >= 2:
        chart_data = CategoryChartData()
        chart_data.categories = dates[: len(spark)]
        ccy = item.get("currency") or ""
        chart_data.add_series(f"Share Price ({ccy})".strip(), tuple(float(v) for v in spark))

        chart_shape = slide.shapes.add_chart(
            XL_CHART_TYPE.LINE, start_x, chart_top, chart_w, chart_h, chart_data
        )
        chart = chart_shape.chart
        chart.has_legend = False
        chart.has_title = True
        chart.chart_title.text_frame.text = f"Share Price Trend ({ccy})" if ccy else "Share Price Trend"
        chart.chart_title.text_frame.paragraphs[0].font.size = Pt(11.5)
        chart.chart_title.text_frame.paragraphs[0].font.bold = True
        chart.chart_title.text_frame.paragraphs[0].font.color.rgb = NAVY

        series = chart.series[0]
        series.format.line.color.rgb = GREEN if (ret_val is None or ret_val >= 0) else RED
        series.format.line.width = Pt(2.25)

        chart.value_axis.tick_labels.font.size = Pt(8.5)
        chart.category_axis.tick_labels.font.size = Pt(8)
    else:
        placeholder = slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, start_x, chart_top, chart_w, chart_h)
        placeholder.fill.solid()
        placeholder.fill.fore_color.rgb = LIGHT_BG
        placeholder.line.color.rgb = BORDER
        ptf = placeholder.text_frame
        pp = ptf.paragraphs[0]
        pp.alignment = PP_ALIGN.CENTER
        pp.text = "No public share price history available for this target."
        pp.font.size = Pt(11)
        pp.font.color.rgb = MUTED

    # ==================== RIGHT COLUMN: EXECUTIVE SUMMARY, DEVELOPMENTS & DD ====================
    brief_md = item.get("brief_markdown") or ""
    exec_lines = _extract_section_bullets(brief_md, "Executive Summary", max_items=2, max_chars=320)
    strat_lines = _extract_section_bullets(brief_md, "Recent Strategic Developments", max_items=3, max_chars=175)
    dd_lines = _extract_section_bullets(brief_md, "Preliminary Due Diligence Questions", max_items=3, max_chars=175)

    right_x = Inches(6.65)
    right_w = Inches(6.23)

    def _add_section_card(top_in: float, height_in: float, heading: str, bullets: List[str], as_bullets: bool = True) -> None:
        card = slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, right_x, Inches(top_in), right_w, Inches(height_in))
        card.fill.solid()
        card.fill.fore_color.rgb = WHITE
        card.line.color.rgb = BORDER
        card.line.width = Pt(1)

        accent_bar = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, right_x, Inches(top_in), Inches(0.07), Inches(height_in))
        accent_bar.fill.solid()
        accent_bar.fill.fore_color.rgb = BLUE
        accent_bar.line.fill.background()

        tb = slide.shapes.add_textbox(right_x + Inches(0.18), Inches(top_in + 0.08), right_w - Inches(0.28), Inches(height_in - 0.14))
        tf_s = tb.text_frame
        tf_s.word_wrap = True
        hp = tf_s.paragraphs[0]
        hp.text = heading
        hp.font.name = "Calibri"
        hp.font.size = Pt(11.5)
        hp.font.bold = True
        hp.font.color.rgb = NAVY

        items_to_render = bullets or ["Not available in retrieved sources."]
        for text_item in items_to_render:
            bp = tf_s.add_paragraph()
            bp.text = f"• {text_item}" if as_bullets else text_item
            bp.font.name = "Calibri"
            bp.font.size = Pt(9.5)
            bp.font.color.rgb = DARK_TEXT
            bp.space_before = Pt(3)

    _add_section_card(1.18, 1.72, "Executive Summary", exec_lines, as_bullets=False)
    _add_section_card(3.04, 1.88, "Recent Strategic Developments", strat_lines, as_bullets=True)

    # Combine DD questions + any saved analyst comments in bottom-right card
    analyst_notes = [n for n in (rev_obj.get("notes") or []) if n]
    bottom_heading = "Preliminary Due Diligence Questions & Analyst Notes" if analyst_notes else "Preliminary Due Diligence Questions"
    bottom_bullets = dd_lines[:2] + [f"Analyst Note: {n}" for n in analyst_notes[:2]] if analyst_notes else dd_lines
    _add_section_card(5.06, 1.79, bottom_heading, bottom_bullets, as_bullets=True)

    # ==================== FOOTER ====================
    footer_tb = slide.shapes.add_textbox(Inches(0.45), Inches(7.05), Inches(12.43), Inches(0.32))
    ftf = footer_tb.text_frame
    fp = ftf.paragraphs[0]
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    reviewer = rev_obj.get("reviewer") or "Pending human sign-off"
    fp.text = (
        f"Generated {today} via ma-brief-agent  |  Sources: {item.get('sources_found', 0)} retrieved "
        f"(Wikipedia, Yahoo Finance, Google News)  |  Review: {rev_status} ({reviewer})"
    )
    fp.font.name = "Calibri"
    fp.font.size = Pt(8.5)
    fp.font.color.rgb = MUTED

    buf = io.BytesIO()
    prs.save(buf)
    return buf.getvalue()
