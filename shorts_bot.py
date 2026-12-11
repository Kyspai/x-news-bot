"""
HABER.EXE YouTube Shorts Otomasyonu (Trafik Köprüsü)

Günde 2 kez otomatik çalışır:
- Öğlen (13:30 TR) -> 'breaking': Günün en yüksek puanlı 1 bomba haberi (35-40 sn)
- Akşam (20:30 TR) -> 'digest': Günün en kritik 3 gelişmesi özeti (35-40 sn)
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
        items = fetch_trending_news(limit_per_feed=8)
        chosen = None
        for it in items:
            if not _is_duplicate_topic(it.title, past_shorts):
                chosen = enrich_news_item(it)
                break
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
