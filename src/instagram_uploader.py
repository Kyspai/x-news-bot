"""
HABER.EXE Instagram Reels Otomatik Yükleyici (Resmi Meta Instagram Graph API v22.0)

Gerekli GitHub Secrets / .env değişkenleri:
- IG_USER_ID      : Instagram İşletme/İçerik Üreticisi hesap ID'si (Meta Graph API)
- IG_ACCESS_TOKEN : Uzun ömürlü (60 gün / System User sınırsız) Meta Page/IG Access Token

Çalışma mantığı:
1. GitHub Actions, üretilen 9:16 MP4'ü public GitHub Release ('latest-short') altına yükler
   ve herkese açık doğrudan HTTPS video_url elde edilir ($0, git geçmişini şişirmez).
2. Meta Graph API ile REELS medya konteyneri oluşturulur.
3. İşleme 'FINISHED' olunca media_publish ile Instagram Reels olarak yayınlanır.
"""

import logging
import os
import time
from typing import Optional

import requests

logger = logging.getLogger(__name__)

GRAPH_FB_BASE = "https://graph.facebook.com/v22.0"
GRAPH_IG_BASE = "https://graph.instagram.com/v22.0"


def _graph_base(access_token: str) -> str:
    """Instagram Login (IGAA...) tokenleri graph.instagram.com, Facebook (EAA...) tokenleri graph.facebook.com kullanır."""
    return GRAPH_IG_BASE if access_token.startswith("IG") else GRAPH_FB_BASE


def has_instagram_credentials() -> bool:
    return bool(
        os.getenv("IG_USER_ID", "").strip()
        and os.getenv("IG_ACCESS_TOKEN", "").strip()
    )


def upload_instagram_reel(
    video_url: str,
    caption: str,
    share_to_feed: bool = True,
) -> Optional[str]:
    """
    Herkese açık HTTPS MP4 bağlantısını resmi Meta Instagram Graph API ile Reels olarak yayınlar.
    Başarılı olursa yayınlanan medya ID'sini döndürür.
    """
    ig_user_id = os.getenv("IG_USER_ID", "").strip()
    access_token = os.getenv("IG_ACCESS_TOKEN", "").strip()

    if not ig_user_id or not access_token:
        logger.info("IG_USER_ID veya IG_ACCESS_TOKEN tanımlı değil; Instagram Reels yüklemesi atlandı.")
        return None
    if not video_url:
        logger.warning("Instagram Reels için geçerli public video_url bulunamadı; yükleme atlandı.")
        return None

    base = _graph_base(access_token)

    # 1) Reels medya konteyneri oluştur
    create_url = f"{base}/{ig_user_id}/media"
    payload = {
        "media_type": "REELS",
        "video_url": video_url,
        "caption": caption[:2100],
        "share_to_feed": "true" if share_to_feed else "false",
        "access_token": access_token,
    }
    resp = requests.post(create_url, data=payload, timeout=30)
    if resp.status_code != 200:
        logger.error("Instagram Reels konteyner hatası (HTTP %d): %s", resp.status_code, resp.text[:300])
        return None

    creation_id = resp.json().get("id")
    if not creation_id:
        logger.error("Instagram Reels creation_id alınamadı: %s", resp.text[:300])
        return None
    logger.info("Instagram Reels konteyneri oluşturuldu: %s (işleniyor...)", creation_id)

    # 2) Meta sunucularında video işlenene kadar bekle (max ~3 dk)
    status_url = f"{base}/{creation_id}"
    for attempt in range(36):
        time.sleep(5)
        st_resp = requests.get(
            status_url,
            params={"fields": "status_code,status", "access_token": access_token},
            timeout=15,
        )
        if st_resp.status_code != 200:
            continue
        data = st_resp.json()
        code = str(data.get("status_code") or "").upper()
        if code == "FINISHED":
            break
        if code in ("ERROR", "EXPIRED"):
            logger.error("Instagram Reels işleme hatası: %s", data)
            return None
        if attempt % 4 == 0:
            logger.info("Instagram Reels işlenme durumu: %s", code or "IN_PROGRESS")
    else:
        logger.error("Instagram Reels işleme zaman aşımına uğradı (>3 dk).")
        return None

    # 3) Reels'i yayınla
    pub_url = f"{base}/{ig_user_id}/media_publish"
    pub_resp = requests.post(
        pub_url,
        data={"creation_id": creation_id, "access_token": access_token},
        timeout=30,
    )
    if pub_resp.status_code != 200:
        logger.error("Instagram Reels yayınlama hatası (HTTP %d): %s", pub_resp.status_code, pub_resp.text[:300])
        return None

    media_id = pub_resp.json().get("id")
    logger.info("Instagram Reels başarıyla yayınlandı! Media ID: %s", media_id)
    return str(media_id) if media_id else None
