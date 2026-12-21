from __future__ import annotations

import io
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

# =============================================================================
# CENTRALIZED DESIGN THEME — Edit colors, fonts & footer branding in one place!
# =============================================================================
PPTX_THEME: Dict[str, Any] = {
    "navy": (15, 37, 55),           # Primary Nordic IB navy (#0F2537)
    "navy_mid": (29, 50, 69),       # Secondary navy hover (#1D3245)
    "accent": (2, 132, 199),        # Corporate sky/steel blue
    "gold": (217, 155, 38),         # Thin executive accent bar
    "text_dark": (15, 23, 42),      # Primary body text (#0F172A)
    "muted": (100, 116, 139),       # Secondary captions & footers (#64748B)
    "light_bg": (248, 250, 252),    # Off-white canvas / table stripe (#F8FAFC)
    "border": (226, 232, 240),      # Crisp hairline border (#E2E8F0)
    "grid": (226, 232, 240),        # Chart gridlines (#E2E8F0)
    "green": (5, 150, 105),         # Positive return / PASS / APPROVED (#059669)
    "green_bg": (236, 253, 245),    # Emerald container (#ECFDF5)
    "amber": (217, 119, 6),         # IN_PROGRESS / WARN (#D97706)
    "amber_bg": (255, 251, 235),    # Amber container (#FFFBEB)
    "red": (220, 38, 38),           # Negative return / REVIEW (#DC2626)
    "red_bg": (254, 242, 242),      # Crimson container (#FEF2F2)
    "white": (255, 255, 255),
    "heading_font": "Segoe UI",
    "body_font": "Calibri",
    "footer_org": "M&A Target Screening & Intelligence Pipeline",
    "confidentiality": "INTERNAL SCREENING DRAFT  •  VERIFY BEFORE BOARD USE",
}


def _clean_md_line(line: str) -> str:
    s = (line or "").strip()
    s = re.sub(r"\[([^\]]+)\]\((https?:\/\/[^\s)]+)\)", r"\1", s)
    s = s.replace("**", "").replace("`", "")
    s = re.sub(r"^\-\s+", "", s)
    s = re.sub(r"^\*\s+", "", s)
    return s.strip()


def _parse_float(val: Any) -> Optional[float]:
    if val is None or isinstance(val, bool):
        return None
    if isinstance(val, (int, float)):
        return float(val)
    s = str(val).strip().replace(",", ".").replace("%", "").replace("x", "").replace(" ", "")
    if not s or s.lower() in ("n/a", "none", "-", "—"):
        return None
    try:
        return float(s)
    except ValueError:
        return None


def _truncate(text: str, max_chars: int) -> str:
    s = re.sub(r"\s+", " ", (text or "").strip())
    if len(s) <= max_chars:
        return s
    return s[: max_chars - 3].rstrip() + "..."


def _extract_section_bullets(
    md: str,
    heading_keyword: str,
    max_items: int = 3,
    max_chars: int = 210,
) -> List[str]:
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
        out.append(_truncate(cleaned, max_chars))
        if len(out) >= max_items:
            break
    return out


def _extract_sources_from_md(md: str, max_items: int = 7) -> List[str]:
    lines = (md or "").splitlines()
    capture = False
    out: List[str] = []
    for raw in lines:
        line = raw.strip()
        if line.startswith("## "):
            capture = "retrieved sources" in line.lower()
            continue
        if not capture or not line.startswith("-"):
            continue
        cleaned = _clean_md_line(line)
        if cleaned:
            out.append(_truncate(cleaned, 125))
        if len(out) >= max_items:
            break
    return out


def _build_action_headline(item: Dict[str, Any]) -> str:
    company = item.get("company_name") or "Target Company"
    ticker = item.get("ticker") or "Private"
    ev = item.get("ev_to_ebitda")
    ret_val = _parse_float(item.get("return_1y_pct"))
    margin = _parse_float(item.get("ebitda_margin_pct"))
    parts = [f"{company} ({ticker})"]
    if ev is not None:
        parts.append(f"{ev}x EV/EBITDA")
    if margin is not None:
        parts.append(f"{margin:.1f}% EBITDA margin")
    if ret_val is not None:
        parts.append(f"{ret_val:+.1f}% 1Y return")
    if len(parts) == 1:
        parts.append("M&A Screening Profile")
    return "  |  ".join(parts)


def _merge_theme(theme: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    merged = dict(PPTX_THEME)
    if theme:
        merged.update(theme)
    return merged


def _init_presentation(template_path: Optional[Path] = None):
    """Initialize a 16:9 presentation, optionally inheriting a corporate .pptx slide master."""
    from pptx import Presentation
    from pptx.util import Inches

    if template_path and Path(template_path).exists():
        prs = Presentation(str(template_path))
    else:
        prs = Presentation()
        prs.slide_width = Inches(13.333)
        prs.slide_height = Inches(7.5)

    # Prefer blank layout if available, else fall back to last layout
    blank_layout = prs.slide_layouts[6] if len(prs.slide_layouts) > 6 else prs.slide_layouts[-1]
    return prs, blank_layout


def _set_slide_bg(slide, rgb_tuple: Tuple[int, int, int]) -> None:
    from pptx.dml.color import RGBColor

    bg = slide.background
    fill = bg.fill
    fill.solid()
    fill.fore_color.rgb = RGBColor(*rgb_tuple)


def _style_table_cell(
    cell,
    text: str,
    font_name: str,
    size_pt: float,
    color_rgb: Tuple[int, int, int],
    bg_rgb: Optional[Tuple[int, int, int]] = None,
    bold: bool = False,
    align=None,
    pad_lr_in: float = 0.08,
    pad_tb_in: float = 0.04,
) -> None:
    from pptx.dml.color import RGBColor
    from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
    from pptx.util import Inches, Pt

    if bg_rgb is not None:
        cell.fill.solid()
        cell.fill.fore_color.rgb = RGBColor(*bg_rgb)
    cell.vertical_anchor = MSO_ANCHOR.MIDDLE
    cell.margin_left = Inches(pad_lr_in)
    cell.margin_right = Inches(pad_lr_in)
    cell.margin_top = Inches(pad_tb_in)
    cell.margin_bottom = Inches(pad_tb_in)

    tf = cell.text_frame
    tf.word_wrap = True
    p = tf.paragraphs[0]
    p.text = str(text)
    p.alignment = align if align is not None else PP_ALIGN.LEFT
    p.font.name = font_name
    p.font.size = Pt(size_pt)
    p.font.bold = bold
    p.font.color.rgb = RGBColor(*color_rgb)


def _add_slide_chrome(
    slide,
    title: str,
    subtitle: str,
    badge_text: str,
    badge_rgb: Tuple[int, int, int],
    page_num: int,
    total_pages: int,
    item: Dict[str, Any],
    theme: Dict[str, Any],
) -> None:
    from pptx.dml.color import RGBColor
    from pptx.enum.shapes import MSO_SHAPE
    from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
    from pptx.util import Inches, Pt

    navy = RGBColor(*theme["navy"])
    gold = RGBColor(*theme["gold"])
    white = RGBColor(*theme["white"])
    muted = RGBColor(*theme["muted"])
    border = RGBColor(*theme["border"])
    h_font = theme["heading_font"]
    b_font = theme["body_font"]

    # Top Navy Banner
    banner = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(0), Inches(0), Inches(13.333), Inches(0.92))
    banner.fill.solid()
    banner.fill.fore_color.rgb = navy
    banner.line.fill.background()

    # Crisp Gold/Executive Accent Line under banner
    accent_line = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(0), Inches(0.92), Inches(13.333), Inches(0.045))
    accent_line.fill.solid()
    accent_line.fill.fore_color.rgb = gold
    accent_line.line.fill.background()

    # Action Title
    t_box = slide.shapes.add_textbox(Inches(0.45), Inches(0.11), Inches(9.7), Inches(0.46))
    ttf = t_box.text_frame
    ttf.word_wrap = True
    tp = ttf.paragraphs[0]
    tp.text = _truncate(title, 82)
    tp.font.name = h_font
    tp.font.size = Pt(18.5)
    tp.font.bold = True
    tp.font.color.rgb = white

    # Subtitle
    s_box = slide.shapes.add_textbox(Inches(0.45), Inches(0.55), Inches(9.7), Inches(0.29))
    stf = s_box.text_frame
    sp = stf.paragraphs[0]
    sp.text = _truncate(subtitle, 118)
    sp.font.name = b_font
    sp.font.size = Pt(10.5)
    sp.font.color.rgb = RGBColor(203, 213, 225)

    # Top-right Status Pill
    badge = slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(10.38), Inches(0.25), Inches(2.5), Inches(0.42))
    badge.fill.solid()
    badge.fill.fore_color.rgb = RGBColor(*badge_rgb)
    badge.line.fill.background()
    btf = badge.text_frame
    btf.word_wrap = False
    btf.vertical_anchor = MSO_ANCHOR.MIDDLE
    bp = btf.paragraphs[0]
    bp.alignment = PP_ALIGN.CENTER
    bp.text = badge_text
    bp.font.name = h_font
    bp.font.size = Pt(9.5)
    bp.font.bold = True
    bp.font.color.rgb = white

    # Footer Hairline
    f_line = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(0.45), Inches(7.02), Inches(12.43), Inches(0.015))
    f_line.fill.solid()
    f_line.fill.fore_color.rgb = border
    f_line.line.fill.background()

    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    rev_obj = item.get("review") or {}
    rev_status = rev_obj.get("status") or "PENDING"
    f_left = slide.shapes.add_textbox(Inches(0.45), Inches(7.08), Inches(10.9), Inches(0.28))
    fltf = f_left.text_frame
    flp = fltf.paragraphs[0]
    flp.text = (
        f"{theme['footer_org']}  |  {today}  |  Sources: {item.get('sources_found', 0)} retrieved  |  "
        f"Review: {rev_status}  |  {theme['confidentiality']}"
    )
    flp.font.name = b_font
    flp.font.size = Pt(7.8)
    flp.font.color.rgb = muted

    f_right = slide.shapes.add_textbox(Inches(11.6), Inches(7.08), Inches(1.28), Inches(0.28))
    frtf = f_right.text_frame
    frp = frtf.paragraphs[0]
    frp.alignment = PP_ALIGN.RIGHT
    frp.text = f"Slide {page_num} / {total_pages}"
    frp.font.name = b_font
    frp.font.size = Pt(8)
    frp.font.bold = True
    frp.font.color.rgb = navy


def _add_card(
    slide,
    left_in: float,
    top_in: float,
    width_in: float,
    height_in: float,
    heading: str,
    lines: List[str],
    theme: Dict[str, Any],
    accent_rgb: Optional[Tuple[int, int, int]] = None,
    as_bullets: bool = True,
    font_size_pt: float = 9.3,
) -> None:
    from pptx.dml.color import RGBColor
    from pptx.enum.shapes import MSO_SHAPE
    from pptx.util import Inches, Pt

    card = slide.shapes.add_shape(
        MSO_SHAPE.ROUNDED_RECTANGLE,
        Inches(left_in),
        Inches(top_in),
        Inches(width_in),
        Inches(height_in),
    )
    card.fill.solid()
    card.fill.fore_color.rgb = RGBColor(*theme["white"])
    card.line.color.rgb = RGBColor(*theme["border"])
    card.line.width = Pt(0.9)

    bar_color = RGBColor(*(accent_rgb or theme["accent"]))
    bar = slide.shapes.add_shape(
        MSO_SHAPE.RECTANGLE,
        Inches(left_in),
        Inches(top_in),
        Inches(0.065),
        Inches(height_in),
    )
    bar.fill.solid()
    bar.fill.fore_color.rgb = bar_color
    bar.line.fill.background()

    tb = slide.shapes.add_textbox(
        Inches(left_in + 0.17),
        Inches(top_in + 0.08),
        Inches(width_in - 0.27),
        Inches(height_in - 0.14),
    )
    tf = tb.text_frame
    tf.word_wrap = True
    hp = tf.paragraphs[0]
    hp.text = heading
    hp.font.name = theme["heading_font"]
    hp.font.size = Pt(11)
    hp.font.bold = True
    hp.font.color.rgb = RGBColor(*theme["navy"])

    rendered = lines or ["Not available in retrieved sources."]
    for txt in rendered:
        bp = tf.add_paragraph()
        bp.text = f"• {txt}" if as_bullets else txt
        bp.font.name = theme["body_font"]
        bp.font.size = Pt(font_size_pt)
        bp.font.color.rgb = RGBColor(*theme["text_dark"])
        bp.space_before = Pt(3.2)


def _get_52w_bounds(item: Dict[str, Any]) -> Tuple[Optional[float], Optional[float], Optional[float]]:
    cur = _parse_float(item.get("price"))
    lo = _parse_float(item.get("week52_low"))
    hi = _parse_float(item.get("week52_high"))
    spark = item.get("sparkline") or []
    if (lo is None or hi is None) and len(spark) >= 2:
        nums = [float(x) for x in spark if x is not None]
        if nums:
            lo = min(nums) if lo is None else lo
            hi = max(nums) if hi is None else hi
    if cur is None and spark:
        cur = float(spark[-1])
    return lo, hi, cur


def _draw_52w_range_bar(
    slide,
    left_in: float,
    top_in: float,
    width_in: float,
    low_v: Optional[float],
    high_v: Optional[float],
    cur_v: Optional[float],
    ccy: str,
    theme: Dict[str, Any],
) -> None:
    from pptx.dml.color import RGBColor
    from pptx.enum.shapes import MSO_SHAPE
    from pptx.enum.text import PP_ALIGN
    from pptx.util import Inches, Pt

    bg_card = slide.shapes.add_shape(
        MSO_SHAPE.ROUNDED_RECTANGLE,
        Inches(left_in),
        Inches(top_in),
        Inches(width_in),
        Inches(0.56),
    )
    bg_card.fill.solid()
    bg_card.fill.fore_color.rgb = RGBColor(*theme["light_bg"])
    bg_card.line.color.rgb = RGBColor(*theme["border"])
    bg_card.line.width = Pt(0.75)

    lbl_tb = slide.shapes.add_textbox(Inches(left_in + 0.12), Inches(top_in + 0.04), Inches(width_in - 0.24), Inches(0.22))
    ltf = lbl_tb.text_frame
    lp = ltf.paragraphs[0]
    if low_v is not None and high_v is not None and high_v > low_v and cur_v is not None:
        pct = max(0.0, min(1.0, (cur_v - low_v) / (high_v - low_v)))
        lp.text = f"52-WEEK TRADING RANGE ({ccy or 'Price'})   •   Current position: {pct * 100:.0f}% of range"
    else:
        lp.text = "52-WEEK TRADING RANGE"
    lp.font.name = theme["heading_font"]
    lp.font.size = Pt(7.8)
    lp.font.bold = True
    lp.font.color.rgb = RGBColor(*theme["muted"])

    if low_v is None or high_v is None or high_v <= low_v or cur_v is None:
        na_tb = slide.shapes.add_textbox(Inches(left_in + 0.12), Inches(top_in + 0.27), Inches(width_in - 0.24), Inches(0.22))
        np = na_tb.text_frame.paragraphs[0]
        np.text = "No public 52-week trading range available."
        np.font.name = theme["body_font"]
        np.font.size = Pt(8.5)
        np.font.color.rgb = RGBColor(*theme["muted"])
        return

    pct = max(0.0, min(1.0, (cur_v - low_v) / (high_v - low_v)))
    track_x = left_in + 0.88
    track_w = width_in - 1.76
    track_y = top_in + 0.34

    # Low label
    lo_tb = slide.shapes.add_textbox(Inches(left_in + 0.08), Inches(top_in + 0.26), Inches(0.76), Inches(0.22))
    lop = lo_tb.text_frame.paragraphs[0]
    lop.text = f"{low_v:.1f}"
    lop.font.name = theme["body_font"]
    lop.font.size = Pt(8.5)
    lop.font.bold = True
    lop.font.color.rgb = RGBColor(*theme["text_dark"])

    # High label
    hi_tb = slide.shapes.add_textbox(Inches(left_in + width_in - 0.84), Inches(top_in + 0.26), Inches(0.76), Inches(0.22))
    hip = hi_tb.text_frame.paragraphs[0]
    hip.alignment = PP_ALIGN.RIGHT
    hip.text = f"{high_v:.1f}"
    hip.font.name = theme["body_font"]
    hip.font.size = Pt(8.5)
    hip.font.bold = True
    hip.font.color.rgb = RGBColor(*theme["text_dark"])

    # Track bar
    track = slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(track_x), Inches(track_y), Inches(track_w), Inches(0.08))
    track.fill.solid()
    track.fill.fore_color.rgb = RGBColor(203, 213, 225)
    track.line.fill.background()

    # Active fill up to current price
    fill_w = max(0.08, track_w * pct)
    active = slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(track_x), Inches(track_y), Inches(fill_w), Inches(0.08))
    active.fill.solid()
    active.fill.fore_color.rgb = RGBColor(*theme["accent"])
    active.line.fill.background()

    # Marker dot
    dot_d = 0.17
    dot_x = track_x + track_w * pct - (dot_d / 2.0)
    dot_y = track_y + 0.04 - (dot_d / 2.0)
    dot = slide.shapes.add_shape(MSO_SHAPE.OVAL, Inches(dot_x), Inches(dot_y), Inches(dot_d), Inches(dot_d))
    dot.fill.solid()
    dot.fill.fore_color.rgb = RGBColor(*theme["navy"])
    dot.line.color.rgb = RGBColor(*theme["white"])
    dot.line.width = Pt(1.2)


def _populate_tear_sheet_slide(
    slide,
    item: Dict[str, Any],
    theme: Dict[str, Any],
    page_num: int = 1,
    total_pages: int = 1,
) -> None:
    from pptx.chart.data import CategoryChartData
    from pptx.dml.color import RGBColor
    from pptx.enum.chart import XL_CHART_TYPE
    from pptx.enum.shapes import MSO_SHAPE
    from pptx.enum.text import PP_ALIGN
    from pptx.util import Inches, Pt

    company = item.get("company_name") or "Target Company"
    ticker = item.get("ticker") or "Private"
    exchange = item.get("exchange") or ""
    sector = item.get("sector") or "Industrial Technology"
    status = item.get("verification_status") or "PASS"
    rev_obj = item.get("review") or {}
    rev_status = rev_obj.get("status") or "PENDING"

    badge_text = "HUMAN APPROVED" if rev_status == "APPROVED" else f"CITATION GATE: {status}"
    badge_rgb = theme["green"] if (rev_status == "APPROVED" or status == "PASS") else theme["red"]
    exch_part = f" ({exchange})" if exchange else ""
    subtitle = f"{ticker}{exch_part}  •  {sector}  •  Executive Target Tear Sheet"

    _add_slide_chrome(
        slide=slide,
        title=_build_action_headline(item),
        subtitle=subtitle,
        badge_text=badge_text,
        badge_rgb=badge_rgb,
        page_num=page_num,
        total_pages=total_pages,
        item=item,
        theme=theme,
    )

    # ---- Left Top: Native IB Financial & Valuation Summary Table ----
    ret_val = _parse_float(item.get("return_1y_pct"))
    ret_text = f"{ret_val:+.1f}%" if ret_val is not None else "N/A"
    ret_rgb = theme["green"] if (ret_val is not None and ret_val >= 0) else (theme["red"] if ret_val is not None else theme["navy"])
    ccy = item.get("currency") or ""
    price_text = f"{item.get('price')} {ccy}".strip() if item.get("price") else "N/A"
    ebitda_val = item.get("ebitda") or "N/A"
    if item.get("ebitda") and item.get("ebitda_margin_pct") is not None:
        ebitda_val = f"{item['ebitda']} ({item['ebitda_margin_pct']}%)"
    ev_text = f"{item['ev_to_ebitda']}x" if item.get("ev_to_ebitda") is not None else "N/A"

    tbl_shape = slide.shapes.add_table(4, 4, Inches(0.45), Inches(1.12), Inches(5.95), Inches(1.36))
    tbl = tbl_shape.table
    tbl.columns[0].width = Inches(1.35)
    tbl.columns[1].width = Inches(1.62)
    tbl.columns[2].width = Inches(1.42)
    tbl.columns[3].width = Inches(1.56)

    h_font, b_font = theme["heading_font"], theme["body_font"]
    headers = ("KEY METRIC", "VALUE", "VALUATION / SIZE", "VALUE")
    for ci, h_txt in enumerate(headers):
        _style_table_cell(
            tbl.cell(0, ci),
            h_txt,
            h_font,
            8.0,
            theme["white"],
            bg_rgb=theme["navy_mid"],
            bold=True,
            align=PP_ALIGN.RIGHT if ci in (1, 3) else PP_ALIGN.LEFT,
        )

    rows_data = [
        ("Share Price", price_text, theme["navy"], "Market Cap", item.get("market_cap") or "N/A", theme["navy"]),
        ("1Y Return", ret_text, ret_rgb, "EV / EBITDA", ev_text, theme["navy"]),
        ("TTM Revenue", item.get("revenue") or "N/A", theme["navy"], "EBITDA (Margin)", ebitda_val, theme["navy"]),
    ]
    for ri, (k1, v1, c1, k2, v2, c2) in enumerate(rows_data, start=1):
        bg = theme["light_bg"] if ri % 2 == 1 else theme["white"]
        _style_table_cell(tbl.cell(ri, 0), k1, b_font, 9.0, theme["muted"], bg_rgb=bg, bold=True)
        _style_table_cell(tbl.cell(ri, 1), v1, h_font, 9.5, c1, bg_rgb=bg, bold=True, align=PP_ALIGN.RIGHT)
        _style_table_cell(tbl.cell(ri, 2), k2, b_font, 9.0, theme["muted"], bg_rgb=bg, bold=True)
        _style_table_cell(tbl.cell(ri, 3), v2, h_font, 9.2, c2, bg_rgb=bg, bold=True, align=PP_ALIGN.RIGHT)

    # ---- Left Mid: 52-Week Trading Range Bar ----
    lo_v, hi_v, cur_v = _get_52w_bounds(item)
    _draw_52w_range_bar(slide, 0.45, 2.58, 5.95, lo_v, hi_v, cur_v, ccy, theme)

    # ---- Left Bottom: Tightly Scaled Native Line Chart ----
    spark = item.get("sparkline") or []
    dates = item.get("sparkline_dates") or [f"W{i + 1}" for i in range(len(spark))]
    chart_top, chart_w, chart_h = Inches(3.26), Inches(5.95), Inches(3.58)

    if len(spark) >= 2:
        vals = [float(v) for v in spark if v is not None]
        chart_data = CategoryChartData()
        chart_data.categories = dates[: len(vals)]
        chart_data.add_series(f"Share Price ({ccy})".strip(), tuple(vals))

        c_shape = slide.shapes.add_chart(
            XL_CHART_TYPE.LINE, Inches(0.45), chart_top, chart_w, chart_h, chart_data
        )
        chart = c_shape.chart
        chart.has_legend = False
        chart.has_title = True
        chart.chart_title.text_frame.text = f"Weekly Share Price Trend ({ccy})" if ccy else "Weekly Share Price Trend"
        tp = chart.chart_title.text_frame.paragraphs[0]
        tp.font.name = h_font
        tp.font.size = Pt(10.5)
        tp.font.bold = True
        tp.font.color.rgb = RGBColor(*theme["navy"])

        series = chart.series[0]
        series.format.line.color.rgb = RGBColor(*(theme["green"] if (ret_val is None or ret_val >= 0) else theme["red"]))
        series.format.line.width = Pt(2.4)

        v_min, v_max = min(vals), max(vals)
        pad = (v_max - v_min) * 0.12 if v_max > v_min else max(1.0, abs(v_min) * 0.05)
        chart.value_axis.minimum_scale = round(v_min - pad, 1)
        chart.value_axis.maximum_scale = round(v_max + pad, 1)
        chart.value_axis.has_major_gridlines = True
        chart.value_axis.major_gridlines.format.line.color.rgb = RGBColor(*theme["grid"])
        chart.value_axis.tick_labels.font.size = Pt(8)
        chart.category_axis.tick_labels.font.size = Pt(7.5)
    else:
        ph = slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(0.45), chart_top, chart_w, chart_h)
        ph.fill.solid()
        ph.fill.fore_color.rgb = RGBColor(*theme["light_bg"])
        ph.line.color.rgb = RGBColor(*theme["border"])
        pp = ph.text_frame.paragraphs[0]
        pp.alignment = PP_ALIGN.CENTER
        pp.text = f"No public share price history available for {company}."
        pp.font.name = b_font
        pp.font.size = Pt(10.5)
        pp.font.color.rgb = RGBColor(*theme["muted"])

    # ---- Right Column: Executive Summary, Developments, DD ----
    brief_md = item.get("brief_markdown") or ""
    exec_lines = _extract_section_bullets(brief_md, "Executive Summary", max_items=2, max_chars=300)
    strat_lines = _extract_section_bullets(brief_md, "Recent Strategic Developments", max_items=3, max_chars=170)
    dd_lines = _extract_section_bullets(brief_md, "Preliminary Due Diligence Questions", max_items=3, max_chars=170)

    _add_card(slide, 6.65, 1.12, 6.23, 1.78, "Executive Summary", exec_lines, theme, theme["accent"], as_bullets=False, font_size_pt=9.4)
    _add_card(slide, 6.65, 3.04, 6.23, 1.88, "Recent Strategic Developments", strat_lines, theme, theme["gold"], as_bullets=True, font_size_pt=9.1)

    analyst_notes = [str(n) for n in (rev_obj.get("notes") or []) if n]
    dd_heading = "Due Diligence Focus & Analyst Notes" if analyst_notes else "Preliminary Due Diligence Questions"
    dd_items = (dd_lines[:2] + [f"Analyst Note: {_truncate(n, 145)}" for n in analyst_notes[:2]]) if analyst_notes else dd_lines
    _add_card(slide, 6.65, 5.06, 6.23, 1.78, dd_heading, dd_items, theme, theme["navy"], as_bullets=True, font_size_pt=9.1)


def build_tear_sheet_pptx(
    item: Dict[str, Any],
    template_path: Optional[Path] = None,
    theme: Optional[Dict[str, Any]] = None,
) -> bytes:
    """Generate an upgraded IB-styled 1-slide (16:9) editable PowerPoint Tear Sheet."""
    t = _merge_theme(theme)
    prs, blank_layout = _init_presentation(template_path)
    slide = prs.slides.add_slide(blank_layout)
    _populate_tear_sheet_slide(slide, item, t, page_num=1, total_pages=1)

    buf = io.BytesIO()
    prs.save(buf)
    return buf.getvalue()


def build_pitch_deck_pptx(
    item: Dict[str, Any],
    template_path: Optional[Path] = None,
    theme: Optional[Dict[str, Any]] = None,
) -> bytes:
    """Generate a 4-slide executive IB-styled M&A Screening Pitch Deck (.pptx)."""
    from pptx.dml.color import RGBColor
    from pptx.enum.shapes import MSO_SHAPE
    from pptx.enum.text import PP_ALIGN
    from pptx.util import Inches, Pt

    t = _merge_theme(theme)
    prs, blank_layout = _init_presentation(template_path)

    company = item.get("company_name") or "Target Company"
    ticker = item.get("ticker") or "Private"
    exchange = item.get("exchange") or "Private / Unlisted"
    sector = item.get("sector") or "Industrial Technology"
    status = item.get("verification_status") or "PASS"
    rev_obj = item.get("review") or {}
    rev_status = rev_obj.get("status") or "PENDING"
    h_font, b_font = t["heading_font"], t["body_font"]
    today = datetime.now(timezone.utc).strftime("%B %d, %Y")

    # =========================================================================
    # SLIDE 1: HERO COVER & HEADLINE THESIS
    # =========================================================================
    s1 = prs.slides.add_slide(blank_layout)
    _set_slide_bg(s1, t["navy"])

    # Left vertical gold strip
    strip = s1.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(0), Inches(0), Inches(0.22), Inches(7.5))
    strip.fill.solid()
    strip.fill.fore_color.rgb = RGBColor(*t["gold"])
    strip.line.fill.background()

    # Subtle decorative top-right block
    deco = s1.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(9.55), Inches(0), Inches(3.783), Inches(7.5))
    deco.fill.solid()
    deco.fill.fore_color.rgb = RGBColor(*t["navy_mid"])
    deco.line.fill.background()

    # Eyebrow label
    eye = s1.shapes.add_textbox(Inches(0.85), Inches(1.42), Inches(8.2), Inches(0.35))
    ep = eye.text_frame.paragraphs[0]
    ep.text = f"M&A TARGET SCREENING PITCH DECK  •  {exchange.upper()}"
    ep.font.name = h_font
    ep.font.size = Pt(11)
    ep.font.bold = True
    ep.font.color.rgb = RGBColor(*t["gold"])

    # Main Company Title
    title_tb = s1.shapes.add_textbox(Inches(0.85), Inches(1.88), Inches(8.2), Inches(1.45))
    ttf = title_tb.text_frame
    ttf.word_wrap = True
    tp = ttf.paragraphs[0]
    tp.text = company
    tp.font.name = h_font
    tp.font.size = Pt(42 if len(company) <= 22 else 34)
    tp.font.bold = True
    tp.font.color.rgb = RGBColor(*t["white"])

    # Subtitle
    sub_tb = s1.shapes.add_textbox(Inches(0.85), Inches(3.22), Inches(8.1), Inches(0.85))
    stf = sub_tb.text_frame
    stf.word_wrap = True
    sp = stf.paragraphs[0]
    sp.text = f"{ticker}  |  {sector}\nPrepared with automated source verification & primary-filing Due Diligence"
    sp.font.name = b_font
    sp.font.size = Pt(16)
    sp.font.color.rgb = RGBColor(203, 213, 225)

    # Right-side Agenda Panel on Cover
    agenda_tb = s1.shapes.add_textbox(Inches(10.0), Inches(1.88), Inches(2.9), Inches(4.4))
    atf = agenda_tb.text_frame
    atf.word_wrap = True
    ap0 = atf.paragraphs[0]
    ap0.text = "DECK OVERVIEW"
    ap0.font.name = h_font
    ap0.font.size = Pt(10.5)
    ap0.font.bold = True
    ap0.font.color.rgb = RGBColor(*t["gold"])
    for idx_a, txt_a in enumerate(
        [
            "01  Cover & Snapshot",
            "02  Executive Tear Sheet\n     & Trading Trend",
            "03  Financial Profile &\n     Filing Due Diligence",
            "04  Human Review Gate\n     & Source Audit Trail",
        ],
        start=1,
    ):
        ap = atf.add_paragraph()
        ap.text = txt_a
        ap.font.name = b_font
        ap.font.size = Pt(12.5)
        ap.font.color.rgb = RGBColor(226, 232, 240)
        ap.space_before = Pt(16 if idx_a > 1 else 14)

    # Bottom 4 KPI cards on cover
    ret_val = _parse_float(item.get("return_1y_pct"))
    cover_kpis = [
        ("MARKET CAP", item.get("market_cap") or "Private / N/A"),
        ("TTM REVENUE", item.get("revenue") or "See Filings"),
        ("EV / EBITDA", f"{item['ev_to_ebitda']}x" if item.get("ev_to_ebitda") is not None else "N/A"),
        ("1Y RETURN", f"{ret_val:+.1f}%" if ret_val is not None else "N/A"),
    ]
    for idx_k, (lbl_k, val_k) in enumerate(cover_kpis):
        lx = 0.85 + idx_k * 2.1
        box = s1.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(lx), Inches(5.12), Inches(1.94), Inches(0.95))
        box.fill.solid()
        box.fill.fore_color.rgb = RGBColor(*t["navy_mid"])
        box.line.color.rgb = RGBColor(51, 85, 118)
        box.line.width = Pt(0.8)

        ktb = s1.shapes.add_textbox(Inches(lx + 0.14), Inches(5.26), Inches(1.66), Inches(0.7))
        ktf = ktb.text_frame
        ktf.word_wrap = True
        p1 = ktf.paragraphs[0]
        p1.text = lbl_k
        p1.font.name = h_font
        p1.font.size = Pt(8.5)
        p1.font.bold = True
        p1.font.color.rgb = RGBColor(148, 163, 184)
        p2 = ktf.add_paragraph()
        p2.text = str(val_k)
        p2.font.name = h_font
        p2.font.size = Pt(16 if len(str(val_k)) <= 12 else 13)
        p2.font.bold = True
        p2.font.color.rgb = RGBColor(*t["white"])
        p2.space_before = Pt(4)

    foot1 = s1.shapes.add_textbox(Inches(0.85), Inches(6.62), Inches(8.2), Inches(0.35))
    fp1 = foot1.text_frame.paragraphs[0]
    fp1.text = f"{today}   •   Citation Gate: {status}   •   Analyst Review: {rev_status}   •   {t['confidentiality']}"
    fp1.font.name = b_font
    fp1.font.size = Pt(9.5)
    fp1.font.color.rgb = RGBColor(148, 163, 184)

    # =========================================================================
    # SLIDE 2: EXECUTIVE TEAR SHEET & TRADING PERFORMANCE
    # =========================================================================
    s2 = prs.slides.add_slide(blank_layout)
    _populate_tear_sheet_slide(s2, item, t, page_num=2, total_pages=4)

    # =========================================================================
    # SLIDE 3: FINANCIAL PROFILE & PRIMARY FILING DUE DILIGENCE
    # =========================================================================
    s3 = prs.slides.add_slide(blank_layout)
    _add_slide_chrome(
        slide=s3,
        title=f"Financial Positioning & Primary Filing Due Diligence — {company}",
        subtitle="Key screening metrics, valuation context & verified PDF report Q&A excerpts",
        badge_text=f"DOCS: {len(item.get('dd_documents') or [])} PDFs",
        badge_rgb=t["accent"],
        page_num=3,
        total_pages=4,
        item=item,
        theme=t,
    )

    lo_v, hi_v, cur_v = _get_52w_bounds(item)
    range_str = (
        f"{lo_v:.1f} – {hi_v:.1f} {item.get('currency') or ''}".strip()
        if (lo_v is not None and hi_v is not None)
        else "N/A"
    )
    margin_v = _parse_float(item.get("ebitda_margin_pct"))
    margin_signal = (
        "Strong (≥20%)" if (margin_v is not None and margin_v >= 20)
        else ("Healthy (10–20%)" if (margin_v is not None and margin_v >= 10)
              else ("Monitor (<10%)" if margin_v is not None else "Check filing"))
    )
    ev_v = _parse_float(item.get("ev_to_ebitda"))
    ev_signal = (
        "Premium (≥15x)" if (ev_v is not None and ev_v >= 15)
        else ("Mid-range (8–15x)" if (ev_v is not None and ev_v >= 8)
              else ("Value (<8x)" if ev_v is not None else "Check filing"))
    )

    fin_rows = [
        ("Market Capitalization", item.get("market_cap") or "N/A", "Public equity size"),
        ("TTM Revenue", item.get("revenue") or "N/A", "Scale & growth base"),
        ("TTM EBITDA", item.get("ebitda") or "N/A", "Operating earnings power"),
        ("EBITDA Margin %", f"{margin_v:.1f}%" if margin_v is not None else "N/A", margin_signal),
        ("EV / EBITDA Multiple", f"{ev_v:.1f}x" if ev_v is not None else "N/A", ev_signal),
        ("1Y Share Price Return", f"{ret_val:+.1f}%" if ret_val is not None else "N/A", "Momentum vs peers"),
        ("52-Week Trading Range", range_str, "Trading band (Low–High)"),
        ("Citations Verified", f"{item.get('citations_used', 0)} / {item.get('sources_found', 0)}", f"Gate: {status}"),
    ]

    ft_shape = s3.shapes.add_table(len(fin_rows) + 1, 3, Inches(0.45), Inches(1.22), Inches(5.8), Inches(4.55))
    ft = ft_shape.table
    ft.columns[0].width = Inches(2.15)
    ft.columns[1].width = Inches(1.65)
    ft.columns[2].width = Inches(2.0)

    for ci, h_txt in enumerate(("METRIC", "REPORTED VALUE", "SCREENING SIGNAL")):
        _style_table_cell(
            ft.cell(0, ci),
            h_txt,
            h_font,
            8.5,
            t["white"],
            bg_rgb=t["navy_mid"],
            bold=True,
            align=PP_ALIGN.RIGHT if ci == 1 else PP_ALIGN.LEFT,
        )

    for ri, (m_lbl, m_val, m_sig) in enumerate(fin_rows, start=1):
        bg = t["light_bg"] if ri % 2 == 1 else t["white"]
        val_rgb = t["navy"]
        if m_lbl == "1Y Share Price Return" and ret_val is not None:
            val_rgb = t["green"] if ret_val >= 0 else t["red"]
        _style_table_cell(ft.cell(ri, 0), m_lbl, b_font, 9.5, t["text_dark"], bg_rgb=bg, bold=True)
        _style_table_cell(ft.cell(ri, 1), str(m_val), h_font, 9.5, val_rgb, bg_rgb=bg, bold=True, align=PP_ALIGN.RIGHT)
        _style_table_cell(ft.cell(ri, 2), m_sig, b_font, 8.8, t["muted"], bg_rgb=bg)

    # Tip box below financial table
    _add_card(
        s3,
        0.45,
        5.94,
        5.8,
        0.88,
        "Linked Financial Modeling Tip",
        ["Export full K2/K3 or IFRS multi-period Excel model (.xlsx) via filing-to-excel for Balance Sheet, NWC & Rule of 40 checks."],
        t,
        accent_rgb=t["gold"],
        as_bullets=False,
        font_size_pt=8.7,
    )

    # Right: Uploaded Filings & Verified DD Q&A Findings
    dd_docs = item.get("dd_documents") or []
    dd_hist = item.get("dd_history") or []
    doc_names = [f"{d.get('report_type', 'Report')}: {d.get('filename', 'filing.pdf')}" for d in dd_docs[:3]]
    if not doc_names and item.get("latest_report_title"):
        doc_names = [f"Latest Filing Detected: {_truncate(item['latest_report_title'], 80)}"]

    _add_card(
        s3,
        6.55,
        1.22,
        6.33,
        1.28,
        "Indexed Primary Filings (Annual & Quarterly Reports)",
        doc_names or ["No PDF filings uploaded yet — upload Annual/Q-Reports in the web app drawer for cited Q&A."],
        t,
        accent_rgb=t["accent"],
        as_bullets=True,
        font_size_pt=9.0,
    )

    if dd_hist:
        qa_lines = []
        for entry in dd_hist[:3]:
            q_txt = _truncate(str(entry.get("question") or "DD Question"), 82)
            a_txt = _truncate(_clean_md_line(str(entry.get("answer") or "")), 165)
            v_tag = "VERIFIED" if entry.get("verified") else "REVIEW"
            qa_lines.append(f"[{v_tag}] Q: {q_txt}\n   A: {a_txt}")
        _add_card(
            s3,
            6.55,
            2.68,
            6.33,
            4.14,
            "Verified PDF Due Diligence Findings (Cited Excerpts)",
            qa_lines,
            t,
            accent_rgb=t["green"],
            as_bullets=False,
            font_size_pt=9.1,
        )
    else:
        brief_md = item.get("brief_markdown") or ""
        dd_fallback = _extract_section_bullets(brief_md, "Preliminary Due Diligence Questions", max_items=4, max_chars=185)
        workstreams = dd_fallback or [
            "Commercial DD: Verify recurring vs. project revenue mix, pricing power & customer concentration.",
            "Financial DD: Reconcile EBITDA adjustments, IFRS 16 leases, NWC seasonality & FCF conversion.",
            "Legal & Tax DD: Inspect contingent liabilities, pending disputes & goodwill impairment notes.",
            "Integration DD: Assess IT stack compatibility, key-person retention & synergy realization timeline.",
        ]
        _add_card(
            s3,
            6.55,
            2.68,
            6.33,
            4.14,
            "Priority Due Diligence Workstreams",
            workstreams,
            t,
            accent_rgb=t["navy"],
            as_bullets=True,
            font_size_pt=9.6,
        )

    # =========================================================================
    # SLIDE 4: GOVERNANCE, HUMAN REVIEW MATRIX & SOURCE AUDIT REGISTRY
    # =========================================================================
    s4 = prs.slides.add_slide(blank_layout)
    rev_badge_rgb = t["green"] if rev_status == "APPROVED" else (t["amber"] if rev_status == "IN_PROGRESS" else t["muted"])
    _add_slide_chrome(
        slide=s4,
        title=f"Governance, Human Review Sign-Off & Source Audit Trail — {company}",
        subtitle="Mandatory verification gates prior to executive or investment committee distribution",
        badge_text=f"REVIEW: {rev_status}",
        badge_rgb=rev_badge_rgb,
        page_num=4,
        total_pages=4,
        item=item,
        theme=t,
    )

    checks = rev_obj.get("checks") or []
    notes = rev_obj.get("notes") or []
    links = rev_obj.get("links") or []
    gate_labels = [
        "1. Financial figures & ownership cross-checked vs primary filings",
        "2. Strategic overlap confirmed with relevant Business Area leaders",
        "3. External URLs verified as current, accurate & authoritative",
    ]
    gt_shape = s4.shapes.add_table(4, 3, Inches(0.45), Inches(1.22), Inches(6.25), Inches(3.75))
    gt = gt_shape.table
    gt.columns[0].width = Inches(2.55)
    gt.columns[1].width = Inches(1.05)
    gt.columns[2].width = Inches(2.65)

    for ci, h_txt in enumerate(("MANDATORY GATE", "STATUS", "ANALYST NOTES & EVIDENCE")):
        _style_table_cell(
            gt.cell(0, ci),
            h_txt,
            h_font,
            8.3,
            t["white"],
            bg_rgb=t["navy_mid"],
            bold=True,
            align=PP_ALIGN.CENTER if ci == 1 else PP_ALIGN.LEFT,
        )

    for i_g, g_lbl in enumerate(gate_labels):
        done = bool(checks[i_g]) if i_g < len(checks) else False
        note_s = str(notes[i_g]).strip() if i_g < len(notes) and notes[i_g] else ""
        link_s = str(links[i_g]).strip() if i_g < len(links) and links[i_g] else ""
        ev_text = " | ".join(x for x in (note_s, link_s) if x) or "Pending verification"
        bg = t["light_bg"] if (i_g + 1) % 2 == 1 else t["white"]
        _style_table_cell(gt.cell(i_g + 1, 0), g_lbl, b_font, 8.9, t["text_dark"], bg_rgb=bg, bold=True)
        _style_table_cell(
            gt.cell(i_g + 1, 1),
            "DONE" if done else "OPEN",
            h_font,
            8.8,
            t["green"] if done else t["amber"],
            bg_rgb=t["green_bg"] if done else t["amber_bg"],
            bold=True,
            align=PP_ALIGN.CENTER,
        )
        _style_table_cell(gt.cell(i_g + 1, 2), _truncate(ev_text, 120), b_font, 8.5, t["muted"], bg_rgb=bg)

    reviewer = rev_obj.get("reviewer") or "Unassigned"
    updated = rev_obj.get("updated_at") or "Not yet reviewed"
    _add_card(
        s4,
        0.45,
        5.16,
        6.25,
        1.65,
        "Sign-Off & Approval Metadata",
        [
            f"Overall Review Status: {rev_status}",
            f"Assigned Reviewer: {reviewer}",
            f"Last Updated: {updated}",
            "Distribution Rule: All 3 gates must show DONE before Board or IC circulation.",
        ],
        t,
        accent_rgb=rev_badge_rgb,
        as_bullets=True,
        font_size_pt=9.1,
    )

    sources = _extract_sources_from_md(item.get("brief_markdown") or "", max_items=8)
    _add_card(
        s4,
        6.98,
        1.22,
        5.9,
        5.59,
        "Retrieved Source Audit Registry",
        sources or ["Sources retrieved via Wikipedia REST API, Yahoo Finance & Google News RSS."],
        t,
        accent_rgb=t["navy"],
        as_bullets=True,
        font_size_pt=8.8,
    )

    buf = io.BytesIO()
    prs.save(buf)
    return buf.getvalue()
