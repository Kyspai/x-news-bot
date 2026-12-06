"""
HABER.EXE v2.0 — HTML/CSS + Playwright Headless Chromium Görsel Motoru

Konsept A (Frosted Glass Broadcast) + Konsept B (Viral Manşet Vurgusu) +
Konsept C (Swiss Dergi Alt Çizgi & Tipografi) karmasıyla 1200x800
ajans/dergi kalitesinde HD haber, piyasa açılışı ve günün özeti kartları üretir.
"""

import base64
import html
import logging
import re
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Optional

logger = logging.getLogger(__name__)

TR_SHORT_MONTHS = {
    1: "OCA", 2: "ŞUB", 3: "MAR", 4: "NİS",
    5: "MAY", 6: "HAZ", 7: "TEM", 8: "AĞU",
    9: "EYL", 10: "EKİ", 11: "KAS", 12: "ARA",
}

CATEGORY_META = {
    "gundem": ("GÜNDEM", "#E63946", "rgba(230, 57, 70, 0.25)"),
    "ekonomi": ("EKONOMİ", "#10B981", "rgba(16, 185, 129, 0.25)"),
    "spor": ("SPOR", "#F97316", "rgba(249, 115, 22, 0.25)"),
    "teknoloji": ("TEKNOLOJİ", "#3B82F6", "rgba(59, 130, 246, 0.25)"),
}

GOOGLE_FONTS_LINK = (
    '<link rel="preconnect" href="https://fonts.googleapis.com">'
    '<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>'
    '<link href="https://fonts.googleapis.com/css2?family=Inter:wght@500;600;700;800&'
    'family=Plus+Jakarta+Sans:wght@700;800&display=swap" rel="stylesheet">'
)


def _image_to_data_uri(image_path: Path) -> str:
    raw = image_path.read_bytes()
    ext = image_path.suffix.lower().lstrip(".")
    mime = "image/png" if ext == "png" else "image/jpeg"
    b64 = base64.b64encode(raw).decode("ascii")
    return f"data:{mime};base64,{b64}"


def _highlight_headline_html(title: str, accent_hex: str) -> str:
    """
    Başlıktaki kritik rakam/oran veya son 2 vurucu kelimeyi kategori rengiyle vurgular
    (Konsept A + B karması: akışta gözü anında yakalayan editoryal vurgu).
    """
    escaped = html.escape(title.strip())

    # 1) Başlıkta somut rakam / yüzde / para birimi varsa onu vurgula
    num_pattern = re.compile(
        r"(%\s?\d[\d.,]*|\d[\d.,]*\s?(?:milyar|milyon|bin|TL|₺|dolar|euro|yıl|gün|kişi|puan|gol|kat|ay|saat)\b)",
        re.IGNORECASE,
    )
    if num_pattern.search(escaped):
        return num_pattern.sub(
            rf'<span class="hl" style="color:{accent_hex};">\1</span>',
            escaped,
            count=1,
        )

    # 2) İki nokta üst üste varsa ilk kısa vurucu kısmı vurgula (ör. "SON DAKİKA: ...")
    if ":" in escaped:
        left, right = escaped.split(":", 1)
        if 3 <= len(left) <= 24:
            return f'<span class="hl" style="color:{accent_hex};">{left}:</span>{right}'

    # 3) Aksi halde son 2 kelimeyi (kısa başlıklarda son 1-2 kelimeyi) kategori rengiyle vurgula
    words = escaped.split()
    if len(words) >= 5:
        head = " ".join(words[:-2])
        tail = " ".join(words[-2:])
        return f'{head} <span class="hl" style="color:{accent_hex};">{tail}</span>'
    if len(words) >= 3:
        head = " ".join(words[:-1])
        tail = words[-1]
        return f'{head} <span class="hl" style="color:{accent_hex};">{tail}</span>'

    return escaped


def _render_html_to_jpg(html_doc: str, output_path: Path, width: int = 1200, height: int = 800) -> Optional[Path]:
    """Playwright Headless Chromium ile HTML/CSS şablonunu 1200x800 cam gibi JPEG'e çevirir."""
    try:
        from playwright.sync_api import sync_playwright
    except Exception as exc:
        logger.warning("Playwright yüklü değil, Pillow yedeğine geçiliyor: %s", exc)
        return None

    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            page = browser.new_page(viewport={"width": width, "height": height}, device_scale_factor=1)
            page.set_content(html_doc, wait_until="networkidle", timeout=15000)
            # Fontların tam yüklendiğinden emin ol
            page.evaluate("() => document.fonts ? document.fonts.ready : Promise.resolve()")
            page.screenshot(path=str(output_path), type="jpeg", quality=95)
            browser.close()
        return output_path
    except Exception as exc:
        logger.warning("Playwright render hatası, Pillow yedeğine geçiliyor: %s", exc)
        return None


def render_hybrid_news_card(
    title: str,
    source: str,
    category: str,
    output_dir: Path,
    photo_path: Optional[Path] = None,
    brand_name: str = "HABER.EXE",
) -> Optional[Path]:
    """
    Konsept A + B + C Karma Haber Kartı (1200x800):
    - Sol üst: Gerçek buzlu cam '● HABER.EXE | KATEGORİ' kapsülü (Konsept A)
    - Gövde: Tam ekran HD fotoğraf + sinematik koyu gradyan + büyük sıkı manşet + vurgu rengi (Konsept A+B)
    - Alt: İnce Swiss ayırıcı çizgi, tarih + kaynak + @HaberExe ve alt kenar vurgu bandı (Konsept C)
    """
    output_dir.mkdir(parents=True, exist_ok=True)
    cat_label, accent_hex, accent_glow = CATEGORY_META.get(category, CATEGORY_META["gundem"])
    tr_now = datetime.now(timezone.utc) + timedelta(hours=3)
    date_str = f"{tr_now.day:02d} {TR_SHORT_MONTHS[tr_now.month]} {tr_now.year}"

    headline_html = _highlight_headline_html(title, accent_hex)
    # Başlık uzunluğuna göre dinamik font boyutu (asla taşmaz, asla kırpılmaz)
    t_len = len(title.strip())
    if t_len <= 48:
        font_size = "56px"
    elif t_len <= 78:
        font_size = "48px"
    else:
        font_size = "42px"

    if photo_path and photo_path.exists():
        bg_uri = _image_to_data_uri(photo_path)
        bg_layer = f'<img class="bg-photo" src="{bg_uri}" alt="" />'
        vignette_css = """
        .vignette {
          position: absolute; inset: 0;
          background:
            linear-gradient(180deg, rgba(8,12,20,0.48) 0%, rgba(8,12,20,0.08) 28%, rgba(8,12,20,0.72) 60%, rgba(8,12,20,0.96) 100%),
            radial-gradient(circle at 85% 20%, rgba(8,12,20,0.0) 0%, rgba(8,12,20,0.45) 100%);
        }
        """
    else:
        bg_layer = '<div class="bg-studio"></div>'
        vignette_css = f"""
        .bg-studio {{
          position: absolute; inset: 0;
          background:
            radial-gradient(circle at 82% 22%, {accent_glow} 0%, transparent 52%),
            radial-gradient(circle at 12% 88%, rgba(230,57,70,0.16) 0%, transparent 45%),
            linear-gradient(160deg, #090D16 0%, #111827 100%);
        }}
        .vignette {{
          position: absolute; inset: 0;
          background-image: radial-gradient(rgba(148,163,184,0.14) 1px, transparent 1px);
          background-size: 28px 28px;
        }}
        """

    brand_display = html.escape(brand_name.replace(" ", "."))
    source_display = html.escape(source.upper())

    doc = f"""<!doctype html>
<html lang="tr">
<head>
<meta charset="utf-8" />
{GOOGLE_FONTS_LINK}
<style>
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  body {{
    width: 1200px; height: 800px; overflow: hidden;
    background: #080C14;
    font-family: 'Plus Jakarta Sans', 'Inter', 'DejaVu Sans', sans-serif;
    color: #F8FAFC;
  }}
  .card {{
    position: relative; width: 1200px; height: 800px; overflow: hidden;
    display: flex; flex-direction: column; justify-content: space-between;
    padding: 44px 54px 36px 54px;
  }}
  .bg-photo {{
    position: absolute; inset: 0; width: 100%; height: 100%;
    object-fit: cover; object-position: center 25%;
    filter: contrast(1.05) saturate(1.06);
  }}
  {vignette_css}
  .top-row {{
    position: relative; z-index: 2;
    display: flex; align-items: center; justify-content: space-between;
  }}
  .glass-pill {{
    display: inline-flex; align-items: center; gap: 14px;
    padding: 11px 22px; border-radius: 999px;
    background: rgba(10, 15, 28, 0.58);
    backdrop-filter: blur(18px); -webkit-backdrop-filter: blur(18px);
    border: 1px solid rgba(255, 255, 255, 0.18);
    box-shadow: 0 10px 28px rgba(0, 0, 0, 0.35);
  }}
  .live-dot {{
    width: 11px; height: 11px; border-radius: 50%;
    background: #EF4444;
    box-shadow: 0 0 12px 3px rgba(239, 68, 68, 0.85);
  }}
  .brand {{
    font-weight: 800; font-size: 21px; letter-spacing: 0.06em; color: #FFFFFF;
  }}
  .sep {{
    width: 1px; height: 20px; background: rgba(255, 255, 255, 0.25);
  }}
  .cat {{
    font-weight: 800; font-size: 19px; letter-spacing: 0.1em; color: {accent_hex};
  }}
  .bottom-content {{
    position: relative; z-index: 2;
    display: flex; flex-direction: column; gap: 24px;
  }}
  .headline-wrap {{
    display: flex; align-items: stretch; gap: 22px;
  }}
  .accent-bar {{
    width: 7px; border-radius: 6px; flex-shrink: 0;
    background: {accent_hex};
    box-shadow: 0 0 18px {accent_glow};
  }}
  .headline {{
    font-size: {font_size}; font-weight: 800; line-height: 1.15;
    letter-spacing: -0.02em; color: #FFFFFF;
    text-shadow: 0 4px 22px rgba(0, 0, 0, 0.55);
    display: -webkit-box; -webkit-line-clamp: 3; -webkit-box-orient: vertical; overflow: hidden;
  }}
  .footer {{
    display: flex; align-items: center; justify-content: space-between;
    padding-top: 18px;
    border-top: 1px solid rgba(255, 255, 255, 0.16);
    font-family: 'Inter', 'DejaVu Sans', sans-serif;
    font-size: 17px; font-weight: 600; letter-spacing: 0.08em;
    color: rgba(226, 232, 240, 0.78);
  }}
  .footer-brand {{
    font-weight: 800; color: #FFFFFF; letter-spacing: 0.05em;
  }}
  .footer-brand span {{ color: #E63946; }}
  .bottom-stripe {{
    position: absolute; left: 0; right: 0; bottom: 0; height: 6px; z-index: 3;
    background: linear-gradient(90deg, {accent_hex} 0%, #E63946 100%);
  }}
</style>
</head>
<body>
  <div class="card">
    {bg_layer}
    <div class="vignette"></div>
    <div class="top-row">
      <div class="glass-pill">
        <span class="live-dot"></span>
        <span class="brand">{brand_display}</span>
        <span class="sep"></span>
        <span class="cat">{cat_label}</span>
      </div>
    </div>
    <div class="bottom-content">
      <div class="headline-wrap">
        <div class="accent-bar"></div>
        <h1 class="headline">{headline_html}</h1>
      </div>
      <div class="footer">
        <div class="footer-brand">HABER<span>.EXE</span></div>
        <div>{date_str} &nbsp;•&nbsp; KAYNAK: {source_display} &nbsp;•&nbsp; @HABEREXE</div>
      </div>
    </div>
    <div class="bottom-stripe"></div>
  </div>
</body>
</html>"""

    out = output_dir / f"hybrid_{uuid.uuid4().hex[:8]}.jpg"
    return _render_html_to_jpg(doc, out)


def render_hybrid_market_card(rates: dict[str, str], date_label: str, output_dir: Path) -> Optional[Path]:
    """1200x800 HTML/CSS Glassmorphic Piyasa Açılışı Bento Kartı."""
    output_dir.mkdir(parents=True, exist_ok=True)
    accents = ["#10B981", "#3B82F6", "#F59E0B", "#F97316"]
    tiles_html = []
    for idx, (label, val) in enumerate(list(rates.items())[:4]):
        color = accents[idx % len(accents)]
        tiles_html.append(
            f"""
            <div class="tile">
              <div class="tile-bar" style="background:{color};"></div>
              <div class="tile-body">
                <div class="tile-label">{html.escape(label)}</div>
                <div class="tile-value">{html.escape(val)}</div>
              </div>
            </div>
            """
        )

    doc = f"""<!doctype html>
<html lang="tr">
<head>
<meta charset="utf-8" />
{GOOGLE_FONTS_LINK}
<style>
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  body {{
    width: 1200px; height: 800px; overflow: hidden;
    background:
      radial-gradient(circle at 12% 15%, rgba(16,185,129,0.22) 0%, transparent 45%),
      radial-gradient(circle at 88% 85%, rgba(59,130,246,0.18) 0%, transparent 48%),
      linear-gradient(155deg, #070B12 0%, #0D1624 100%);
    font-family: 'Plus Jakarta Sans', 'Inter', 'DejaVu Sans', sans-serif;
    color: #F8FAFC;
  }}
  .wrap {{
    position: relative; width: 1200px; height: 800px;
    padding: 46px 56px 38px 56px;
    display: flex; flex-direction: column; justify-content: space-between;
  }}
  .grid-bg {{
    position: absolute; inset: 0;
    background-image: radial-gradient(rgba(148,163,184,0.14) 1px, transparent 1px);
    background-size: 28px 28px;
  }}
  .top {{
    position: relative; z-index: 2;
    display: flex; align-items: center; justify-content: space-between;
  }}
  .glass-pill {{
    display: inline-flex; align-items: center; gap: 14px;
    padding: 11px 22px; border-radius: 999px;
    background: rgba(15, 23, 42, 0.72);
    border: 1px solid rgba(255, 255, 255, 0.14);
  }}
  .dot {{ width: 11px; height: 11px; border-radius: 50%; background: #10B981; box-shadow: 0 0 12px #10B981; }}
  .brand {{ font-weight: 800; font-size: 20px; letter-spacing: 0.06em; }}
  .sep {{ width: 1px; height: 18px; background: rgba(255,255,255,0.22); }}
  .tag {{ font-weight: 800; font-size: 18px; letter-spacing: 0.1em; color: #10B981; }}
  .date {{ font-family: 'Inter', sans-serif; font-size: 21px; font-weight: 600; color: #94A3B8; }}
  .title {{ position: relative; z-index: 2; font-size: 46px; font-weight: 800; letter-spacing: -0.02em; margin-top: 8px; }}
  .tiles {{
    position: relative; z-index: 2;
    display: grid; grid-template-columns: 1fr 1fr; gap: 26px;
    margin: 18px 0;
  }}
  .tile {{
    display: flex; align-items: stretch; gap: 22px;
    padding: 30px 28px; border-radius: 20px;
    background: rgba(17, 25, 40, 0.78);
    border: 1px solid rgba(255, 255, 255, 0.11);
    box-shadow: 0 12px 30px rgba(0, 0, 0, 0.32);
  }}
  .tile-bar {{ width: 7px; border-radius: 6px; }}
  .tile-label {{
    font-family: 'Inter', sans-serif; font-size: 20px; font-weight: 700;
    letter-spacing: 0.09em; color: #94A3B8; margin-bottom: 12px;
  }}
  .tile-value {{
    font-size: 56px; font-weight: 800; letter-spacing: -0.02em;
    font-variant-numeric: tabular-nums; color: #FFFFFF;
  }}
  .footer {{
    position: relative; z-index: 2;
    display: flex; align-items: center; justify-content: space-between;
    padding-top: 18px; border-top: 1px solid rgba(255,255,255,0.12);
    font-family: 'Inter', sans-serif; font-size: 17px; font-weight: 600; color: #94A3B8;
  }}
  .footer strong {{ color: #FFFFFF; }}
  .footer strong span {{ color: #E63946; }}
  .stripe {{ position: absolute; left: 0; right: 0; bottom: 0; height: 6px; background: linear-gradient(90deg, #10B981, #3B82F6); }}
</style>
</head>
<body>
  <div class="wrap">
    <div class="grid-bg"></div>
    <div class="top">
      <div class="glass-pill">
        <span class="dot"></span>
        <span class="brand">HABER.EXE</span>
        <span class="sep"></span>
        <span class="tag">PİYASA AÇILIŞI</span>
      </div>
      <div class="date">{html.escape(date_label)}</div>
    </div>
    <h1 class="title">Günün Piyasa Verileri</h1>
    <div class="tiles">{''.join(tiles_html)}</div>
    <div class="footer">
      <strong>HABER<span>.EXE</span></strong>
      <div>Anlık piyasa verilerinden derlenmiştir &nbsp;•&nbsp; @HaberExe</div>
    </div>
    <div class="stripe"></div>
  </div>
</body>
</html>"""

    out = output_dir / f"market_{uuid.uuid4().hex[:8]}.jpg"
    return _render_html_to_jpg(doc, out)


def render_hybrid_digest_card(headlines: list[str], date_label: str, output_dir: Path) -> Optional[Path]:
    """1200x800 HTML/CSS 2 Sütunlu Dergi + Glassmorphic Bento Günün Özeti Kartı."""
    output_dir.mkdir(parents=True, exist_ok=True)
    shown = headlines[:5]
    parts = date_label.split()
    day_str = parts[0] if parts else ""
    rest_str = " ".join(parts[1:]).upper() if len(parts) > 1 else date_label.upper()

    colors = ["#E63946", "#10B981", "#3B82F6", "#F97316", "#F59E0B"]
    rows_html = []
    for idx, h in enumerate(shown, start=1):
        c = colors[(idx - 1) % len(colors)]
        rows_html.append(
            f"""
            <div class="row">
              <div class="row-bar" style="background:{c};"></div>
              <div class="num" style="border-color:{c}; color:#fff; background:{c}28;">0{idx}</div>
              <div class="row-text">{html.escape(h.strip())}</div>
            </div>
            """
        )

    doc = f"""<!doctype html>
<html lang="tr">
<head>
<meta charset="utf-8" />
{GOOGLE_FONTS_LINK}
<style>
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  body {{
    width: 1200px; height: 800px; overflow: hidden;
    background:
      radial-gradient(circle at 14% 18%, rgba(230,57,70,0.22) 0%, transparent 44%),
      radial-gradient(circle at 88% 84%, rgba(59,130,246,0.20) 0%, transparent 48%),
      linear-gradient(160deg, #070A12 0%, #0E1525 100%);
    font-family: 'Plus Jakarta Sans', 'Inter', 'DejaVu Sans', sans-serif;
    color: #F8FAFC;
  }}
  .wrap {{
    position: relative; width: 1200px; height: 800px;
    display: grid; grid-template-columns: 380px 1fr;
  }}
  .left {{
    position: relative; padding: 48px 36px 42px 48px;
    border-right: 1px solid rgba(255,255,255,0.10);
    display: flex; flex-direction: column; justify-content: space-between;
    background-image: radial-gradient(rgba(148,163,184,0.14) 1px, transparent 1px);
    background-size: 24px 24px;
  }}
  .left-stripe {{ position: absolute; left: 0; top: 0; bottom: 0; width: 8px; background: linear-gradient(180deg, #E63946, #F59E0B); }}
  .brand-pill {{
    display: inline-flex; align-items: center; gap: 10px; width: fit-content;
    padding: 9px 18px; border-radius: 999px;
    background: rgba(230, 57, 70, 0.92);
    font-size: 18px; font-weight: 800; letter-spacing: 0.06em;
  }}
  .dot {{ width: 9px; height: 9px; border-radius: 50%; background: #FFFFFF; }}
  .hero {{ margin-top: 28px; font-size: 62px; font-weight: 800; line-height: 1.02; letter-spacing: -0.02em; }}
  .hero span {{ color: #E63946; display: block; }}
  .bar {{ width: 96px; height: 6px; border-radius: 4px; background: #F59E0B; margin: 26px 0; }}
  .day {{ font-size: 82px; font-weight: 800; line-height: 0.95; letter-spacing: -0.03em; }}
  .month {{ font-family: 'Inter', sans-serif; font-size: 22px; font-weight: 700; letter-spacing: 0.12em; color: #94A3B8; margin-top: 8px; }}
  .count-pill {{
    margin-top: 28px; width: fit-content; padding: 9px 16px; border-radius: 10px;
    background: rgba(15, 23, 42, 0.8); border: 1px solid rgba(255,255,255,0.12);
    font-family: 'Inter', sans-serif; font-size: 15px; font-weight: 700; letter-spacing: 0.08em; color: #CBD5E1;
  }}
  .left-foot {{ font-family: 'Inter', sans-serif; font-size: 16px; color: #94A3B8; }}
  .left-foot strong {{ display: block; font-size: 20px; color: #FFFFFF; margin-top: 4px; }}
  .right {{
    padding: 46px 48px;
    display: flex; flex-direction: column; justify-content: center; gap: 16px;
  }}
  .row {{
    position: relative; display: flex; align-items: center; gap: 18px;
    padding: 20px 24px 20px 20px; border-radius: 16px;
    background: rgba(17, 25, 40, 0.80);
    border: 1px solid rgba(255, 255, 255, 0.10);
    box-shadow: 0 8px 24px rgba(0, 0, 0, 0.28);
  }}
  .row-bar {{ width: 5px; height: 52px; border-radius: 4px; flex-shrink: 0; }}
  .num {{
    width: 48px; height: 48px; border-radius: 12px; border: 2px solid;
    display: flex; align-items: center; justify-content: center; flex-shrink: 0;
    font-family: 'Inter', sans-serif; font-size: 20px; font-weight: 800;
  }}
  .row-text {{
    font-size: 25px; font-weight: 700; line-height: 1.28; color: #F1F5F9;
  }}
</style>
</head>
<body>
  <div class="wrap">
    <div class="left">
      <div class="left-stripe"></div>
      <div>
        <div class="brand-pill"><span class="dot"></span>HABER.EXE</div>
        <div class="hero">GÜNÜN<span>ÖZETİ</span></div>
        <div class="bar"></div>
        <div class="day">{html.escape(day_str)}</div>
        <div class="month">{html.escape(rest_str)}</div>
        <div class="count-pill">{len(shown)} ÖNE ÇIKAN GELİŞME</div>
      </div>
      <div class="left-foot">
        Günü tek karede yakala
        <strong>@HaberExe</strong>
      </div>
    </div>
    <div class="right">
      {''.join(rows_html)}
    </div>
  </div>
</body>
</html>"""

    out = output_dir / f"digest_{uuid.uuid4().hex[:8]}.jpg"
    return _render_html_to_jpg(doc, out)
