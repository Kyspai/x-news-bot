"""
YouTube Data API v3 Shorts Yükleyici (Ücretsiz Resmi API)

Gerekli GitHub Secrets (hazır olduğunda):
- YT_CLIENT_ID
- YT_CLIENT_SECRET
- YT_REFRESH_TOKEN
"""

import logging
import os
from pathlib import Path
from typing import Optional

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload

logger = logging.getLogger(__name__)

YOUTUBE_UPLOAD_SCOPE = ["https://www.googleapis.com/auth/youtube.upload"]


def has_youtube_credentials() -> bool:
    return all(
        os.getenv(k, "").strip()
        for k in ("YT_CLIENT_ID", "YT_CLIENT_SECRET", "YT_REFRESH_TOKEN")
    )


def upload_youtube_short(
    video_path: Path,
    title: str,
    description: str,
    tags: list[str],
    privacy_status: str = "public",
) -> Optional[str]:
    """MP4 Shorts videosunu YouTube Data API v3 ile yükler ve video URL'sini döndürür."""
    if not has_youtube_credentials():
        logger.warning(
            "YouTube API anahtarları (YT_CLIENT_ID / YT_CLIENT_SECRET / YT_REFRESH_TOKEN) henüz tanımlı değil. "
            "Video başarıyla üretildi ancak YouTube yüklemesi atlandı."
        )
        return None

    creds = Credentials(
        token=None,
        refresh_token=os.getenv("YT_REFRESH_TOKEN", "").strip(),
        token_uri="https://oauth2.googleapis.com/token",
        client_id=os.getenv("YT_CLIENT_ID", "").strip(),
        client_secret=os.getenv("YT_CLIENT_SECRET", "").strip(),
        scopes=YOUTUBE_UPLOAD_SCOPE,
    )
    creds.refresh(Request())

    youtube = build("youtube", "v3", credentials=creds, cache_discovery=False)
    body = {
        "snippet": {
            "title": title[:100],
            "description": description[:4800],
            "tags": tags,
            "categoryId": "25",  # 25 = News & Politics
            "defaultLanguage": "tr",
            "defaultAudioLanguage": "tr",
        },
        "status": {
            "privacyStatus": privacy_status,
            "selfDeclaredMadeForKids": False,
        },
    }

    media = MediaFileUpload(str(video_path), mimetype="video/mp4", resumable=True, chunksize=4 * 1024 * 1024)
    request = youtube.videos().insert(part="snippet,status", body=body, media_body=media)

    response = None
    while response is None:
        _, response = request.next_chunk()

    video_id = response["id"]
    url = f"https://youtube.com/shorts/{video_id}"
    logger.info("YouTube Shorts başarıyla yayınlandı! URL: %s", url)
    return url
