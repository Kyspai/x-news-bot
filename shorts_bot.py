"""
HABER.EXE YouTube Shorts Otomasyonu (Trafik Köprüsü)

Günde 2 kez otomatik çalışır:
- Öğlen (13:45 TR) -> 'breaking': Günün en yüksek puanlı 1 bomba haberi (35-40 sn)
- Akşam (20:45 TR) -> 'digest': Günün en kritik 3 gelişmesi özeti (35-40 sn)
Her videonun sonunda izleyiciyi @HaberExe X sayfasına yönlendirir.
"""

import json
import logging
import os
import re
import shutil
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

from config import BASE_DIR, DATA_DIR, DRY_RUN
from src.news_fetcher import enrich_news_item, fetch_trending_news
from src.shorts_engine import build_news_short
from src.special_posts import _collect_todays_headlines
from src.storage import PostedNewsStore
from src.youtube_uploader import has_youtube_credentials, upload_youtube_short

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger("haber-exe-shorts")

SHORTS_STATE_FILE = DATA_DIR / "posted_shorts.json"
SHORTS_OUT_DIR = BASE_DIR / "output_shorts"
SHORTS_WORK_DIR = BASE_DIR / "tmp_shorts"


# Shorts / Reels izlenme tutma (retention) skorlaması:
# 4 günlük canlı veriye göre Büyük 3'lü/Milli Takım spor, cebe dokunan ekonomi ve sıcak sokak gündemi
# kuru kurumsal/teknik haberlere göre 20x-80x daha yüksek izlenme alıyor.
_VIRAL_SPORTS_KW = (
    "galatasaray", "fenerbahçe", "beşiktaş", "trabzonspor", "milli takım",
    "şampiyonlar ligi", "avrupa ligi", "derbi", "transfer", "kadro", "euro 2028",
    "arda güler", "kenan yıldız", "osimhen", "icardi", "okan buruk", "mourinho",
)
_VIRAL_POCKET_KW = (
    "asgari ücret", "emekli", "maaş", "zam", "gram altın", "çeyrek altın", "altın",
    "dolar", "benzin", "motorin", "akaryakıt", "kredi kartı", "vergi", "kira",
    "enflasyon", "memur", "eyt", "ikramiye", "fatura", "indirim",
)
_VIRAL_STREET_KW = (
    "kar tatili", "okullar tatil", "deprem", "kabine", "yasak", "ceza",
    "rekor", "sınav", "yks", "kpss", "ehliyet", "trafik", "whatsapp", "instagram",
)
_LOW_RETENTION_KW = (
    "su ürünleri", "protokol", "ziyaret etti", "sempozyum", "ödül töreni",
    "fuar", "konferans", "yörüngede", "belediye meclisi", "iş birliği anlaşması",
)


def _shorts_viral_score(item) -> float:
    """Haberin dikey video (Shorts/Reels) izlenme potansiyelini puanlar."""
    text = f"{item.title} {item.summary}".lower()
    score = float(getattr(item, "engagement_score", 0.0))
    if any(k in text for k in _VIRAL_SPORTS_KW):
        score += 18.0
    if any(k in text for k in _VIRAL_POCKET_KW):
        score += 15.0
    if any(k in text for k in _VIRAL_STREET_KW):
        score += 11.0
    if any(k in text for k in _LOW_RETENTION_KW):
        score -= 10.0
    return score


def _title_tokens(text: str) -> set[str]:
    stop = {"ve", "ile", "için", "bir", "bu", "da", "de", "son", "dakika", "haber", "yeni", "açıkladı"}
    return {w for w in re.findall(r"[a-zçğıöşü0-9]{4,}", text.lower()) if w not in stop}


def _is_duplicate_topic(title: str, past_titles: list[str]) -> bool:
    """Farklı RSS kaynaklarından gelen aynı konulu haberlerin Shorts'ta tekrarını engeller."""
    if title in past_titles:
        return True
    cur = _title_tokens(title)
    if not cur:
        return False
    for prev in past_titles[-40:]:
        pt = _title_tokens(prev)
        if not pt:
            continue
        overlap = len(cur & pt) / float(min(len(cur), len(pt)))
        if overlap >= 0.45:
            return True
    return False


def _load_shorts_history() -> list[str]:
    if not SHORTS_STATE_FILE.exists():
        return []
    try:
        return list(json.loads(SHORTS_STATE_FILE.read_text(encoding="utf-8")).get("titles", []))
    except Exception:
        return []


def _save_shorts_history(titles: list[str]) -> None:
    SHORTS_STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
    SHORTS_STATE_FILE.write_text(
        json.dumps({"titles": titles[-200:]}, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def _resolve_short_mode() -> str:
    explicit = os.getenv("SHORT_MODE", "auto").strip().lower()
    if explicit in {"breaking", "digest"}:
        return explicit
    tr_hour = (datetime.now(timezone.utc) + timedelta(hours=3)).hour
    return "digest" if tr_hour >= 18 else "breaking"


def run() -> int:
    mode = _resolve_short_mode()
    logger.info("HABER.EXE Shorts motoru başlatıldı (MODE=%s, DRY_RUN=%s)", mode, DRY_RUN)

    past_shorts = _load_shorts_history()
    store = PostedNewsStore()

    hero_photo_url = None
    if mode == "breaking":
        items = fetch_trending_news(limit_per_feed=10)
        candidates = [it for it in items if not _is_duplicate_topic(it.title, past_shorts)]
        candidates.sort(key=_shorts_viral_score, reverse=True)
        chosen = enrich_news_item(candidates[0]) if candidates else None
        if chosen:
            logger.info("Viral Shorts puanı %.1f -> seçilen haber: %s", _shorts_viral_score(chosen), chosen.title)
        if not chosen:
            logger.info("Shorts için yeni haber bulunamadı.")
            return 0
        hero_photo_url = chosen.image_url
        source_context = (
            f"Kategori: {chosen.category}\n"
            f"Kaynak: {chosen.source}\n"
            f"Başlık: {chosen.title}\n"
            f"Özet: {chosen.summary}\n"
            f"Detay: {chosen.article_text[:1200]}"
        )
        history_key = chosen.title
    else:
        headlines = _collect_todays_headlines(store.posted_titles)[:3]
        if len(headlines) < 3:
            items = fetch_trending_news(limit_per_feed=6)
            for it in items:
                if it.title not in headlines:
                    headlines.append(it.title)
                if len(headlines) >= 3:
                    break
        source_context = "Bugünün en kritik 3 gelişmesi:\n" + "\n".join(
            f"{i}. {h}" for i, h in enumerate(headlines[:3], start=1)
        )
        tr_today = (datetime.now(timezone.utc) + timedelta(hours=3)).strftime("%d.%m.%Y")
        history_key = f"DIGEST-{tr_today}"

    out_mp4 = SHORTS_OUT_DIR / f"haber_exe_{mode}.mp4"
    package = build_news_short(
        source_context,
        mode,
        SHORTS_WORK_DIR,
        out_mp4,
        hero_photo_url=hero_photo_url,
    )

    logger.info("=" * 60)
    logger.info("Başlık: %s", package.title)
    logger.info("Süre: %.1f sn", package.total_duration)
    logger.info("Açıklama:\n%s", package.description)
    logger.info("Dosya: %s", package.video_path)
    logger.info("=" * 60)

    # Instagram Reels / çapraz yayın için metadata kaydet
    meta_path = SHORTS_OUT_DIR / "latest_meta.json"
    meta_path.write_text(
        json.dumps(
            {
                "title": package.title,
                "caption": f"{package.title.replace('#Shorts', '').strip()}\n\n{package.description}\n\n#reels #haber #gündem #haberexe",
                "video_file": package.video_path.name,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    if not DRY_RUN and has_youtube_credentials():
        yt_url = upload_youtube_short(
            video_path=package.video_path,
            title=package.title,
            description=package.description,
            tags=package.tags,
            privacy_status="public",
        )
        if yt_url:
            past_shorts.append(history_key)
            _save_shorts_history(past_shorts)
    else:
        logger.info("DRY_RUN veya YouTube anahtarı eksik — video artifact önizlemesi olarak hazırlandı.")

    if SHORTS_WORK_DIR.exists():
        shutil.rmtree(SHORTS_WORK_DIR, ignore_errors=True)

    return 0


if __name__ == "__main__":
    sys.exit(run())
