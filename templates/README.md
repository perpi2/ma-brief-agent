# Custom PowerPoint Templates & Theme Branding

## Option 1: Drop in Your Own Company Master Template
Save any 16:9 corporate PowerPoint file in this folder as:

```
templates/corporate_template.pptx
```

When present, `app.py` automatically loads it for both **4-Slide Pitch Decks** and **1-Slide Tear Sheets** so generated slides inherit your organization's slide master, logo, fonts, and theme.

## Option 2: Quick Color & Font Tweaks (No Template Needed)
Open `ma_brief_agent/pptx_export.py` and edit the `PPTX_THEME` dictionary at the top of the file:
- `navy`, `navy_mid`, `accent`, `gold` — brand palette (RGB tuples)
- `heading_font`, `body_font` — typography (`Segoe UI`, `Calibri`, `Arial`, etc.)
- `footer_org`, `confidentiality` — bottom footer text on every slide

All exported shapes, tables, 52-week range bars, and charts are **100% native editable PowerPoint objects** — you can drag, resize, recolor, and edit numbers directly inside PowerPoint.
