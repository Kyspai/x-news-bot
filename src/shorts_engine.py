"""
HABER.EXE Shorts Video Üretim Motoru (30-45 sn • 9 Cümle • 9 Ayrı AI 2D Vektör Sahne)

Standartlar:
- Her cümleye mutlaka yeni bir 9:16 2D vektör & infografik sahne (gemini-nano-banana-2.1)
- Baştan sona tek tutarlı ses: Google Gemini TTS 'Sadaltager' (gemini-3.8-flash-tts)
- Yaylanan (spring overshoot) pop-up sahne başlıkları + kelime kelime parlayan karaoke serif altyazı
- 30-45 saniye sıkı viral süre (60 sn üstüne çıkmaz)
- Her video sonunda @HaberExe X sayfasına trafik yönlendirmesi
"""

import base64
import io
import json
import logging
import os
import random
import re
import subprocess
import threading
import time
import urllib.parse
import wave
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Optional

import requests
from google import genai
from PIL import Image, ImageDraw, ImageEnhance, ImageFilter

from config import GEMINI_API_KEY, GEMINI_MODEL, USER_AGENT

PEXELS_API_KEY = os.getenv("PEXELS_API_KEY", "").strip()

logger = logging.getLogger(__name__)

TTS_MODEL = "gemini-3.8-flash-tts"
TTS_VOICE = "Sadaltager"
IMAGE_MODEL_PRIMARY = "gemini-nano-banana-2.1"
IMAGE_MODEL_BACKUP = "gemini-3.1-flash-lite-image"

SCRIPT_SYSTEM_INSTRUCTION = """Sen viral Türkçe haber Shorts/Reels senaristisin (HABER.EXE kanalı).
Verilen haber(ler)den 35-40 saniyelik, yüksek izlenme tutma oranına (%90+) sahip, TAM 9 VURUCU CÜMLELİK bir dikey video senaryosu yazacaksın.

ZORUNLU HOOK KÜTÜPHANESİ & SENARYO KURALLARI:
1. `scenes` dizisi KESİNLİKLE tam 9 öğe içermelidir (ne 8 ne 10).
2. İLK YARIM SANİYE KURALI (1. Cümle):
   - "Selam", "Merhaba", "Bu videoda", "Haftalık özet" gibi sıkıcı girişler KESİNLİKLE YASAK!
   - İlk kelime doğrudan konunun çarpıcı sonucu, rakamı veya kırılması olsun.
   - İçinden 3 farklı açılış kalıbı (Sonucu göster / Bedel & Uyarı / Ters Hüküm / Sayı ile Kıyas / Büyük Kırılma) düşün ve en sert olanı seç.
   - Açılış sırası: İlk 2 saniyede Kanıt (somut rakam/olay) + Vaat (izleyici neden sonuna kadar izlesin).
3. Her cümle (`sentence`) kısa, akıcı, doğal konuşma dilinde ve 7-13 kelime arasında olmalıdır (toplam süre 32-44 saniye):
   - 1. cümle: İlk yarım saniyede kaydırmayı durduran kanıtlı kanca.
   - 2-7. cümleler: Somut veriler, kararlar, etkiler (bilgi uydurma, tıklama yemi yapma; kancanın vaadini mutlaka doldur).
   - 8. cümle: Klişe "Ne düşünüyorsunuz?" YASAK! Bunun yerine yorum savaşı başlatan somut A/B kıyas sorusu yaz (ör. "Bu tabloda altın mı, borsa mı daha mantıklı?").
   - 9. cümle: "Anlık son dakika gelişmeleri için X'te HaberExe'yi takip etmeyi unutma." (veya çok yakın doğal X yönlendirmesi).
4. "AI YAZMIŞ" İŞARETLERİ YASAK: Uzun tire (—), motivasyon posteri tonu, boş karşıtlık ("X ile Y arasındaki fark bu") ve klişe dolgu sözler kesinlikle kullanma.
5. YOUTUBE BAŞLIĞI (`youtube_title`):
   - Maksimum 55 karakter + " #Shorts" (ana kelime ve hüküm en başta olsun, mobil ekranda kesilmesin).
   - 7 viral aileden birini kullan: Gizli Gerçek ("...asıl nedeni"), Uyarı/Bedel ("...gizli maliyeti"), Kıyasla ("A mı B mi"), Büyük Kırılma ("...yeni dönem").
   - Kapak/sahne başlıkları (`card_title`) 2-4 kelimelik büyük harfli kısa başlık olsun ve YouTube başlığını birebir tekrar etmesin.
6. Her sahne için `stock_query` (2-3 kelimelik SOMUT İngilizce gerçek fotoğraf arama terimi) ve `visual_prompt` (İngilizce) yaz:
   - KRİTİK GÖRSEL ALAKA KURALI: Her sahnenin `stock_query` değeri MUTLAKA o anki aktif haberin gerçek konusuyla birebir alakalı 2-3 kelimelik somut İngilizce nesne/mekan olmalı (ör. "gold bullion bars", "US dollar banknotes", "euro banknotes", "stock market chart", "Istanbul traffic snow", "central bank building"). ASLA "vs", "versus", "thoughtful person", "icon", "concept", "question mark", "social media button" gibi belirsiz veya alakasız kelimeler YAZMA!
   - 9 sahnenin TAMAMI birbirinden görsel olarak FARKLI kompozisyonlarda olmalı (aynı sahne tekrarlanamaz).
   - Harita gerekiyorsa gerçekçi kartografik kıyı şeritleri, izohips çizgileri ve pusula gülü belirt.
   - Görselin içine HİÇBİR YAZI/METİN KOYMA ("no text, no letters, no numbers, no watermark").
   - Eğer aynı insan/yetkili birden fazla sahnede geçiyorsa `character_lock` alanındaki tam aynı 2D karakter tasarımını koru.
7. Sadece geçerli saf JSON döndür (markdown kod bloğu ekleme).

JSON Şeması:
{
  "youtube_title": "Ana Kelime Başta Çarpıcı Başlık (max 55 kr) #Shorts",
  "youtube_description": "Kısa özet + https://x.com/HaberExe takip çağrısı + hashtagler",
  "youtube_tags": ["haber", "gündem", "son dakika", "shorts", "haberexe"],
  "character_lock": "none veya tutarlı 2D karakter tanımı",
  "scenes": [
    {
      "sentence": "Türkçe konuşma cümlesi",
      "card_title": "KISA BAŞLIK",
      "stock_query": "2-3 word English stock video/photo query (e.g. gold bars finance, istanbul snow, stock market chart)",
      "visual_prompt": "2D flat vector editorial infographic illustration of ..., vertical 9:16 composition, no text, no letters, no watermark"
    }
  ]
}"""


@dataclass
class SceneAsset:
    index: int
    sentence: str
    card_title: str
    visual_prompt: str
    audio_path: Path
    media_path: Path
    is_video: bool
    duration_sec: float


@dataclass
class ShortPackage:
    video_path: Path
    title: str
    description: str
    tags: list[str]
    total_duration: float


def _extract_json(raw: str) -> dict:
    cleaned = raw.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
        cleaned = re.sub(r"\s*```$", "", cleaned)
    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start != -1 and end != -1:
        cleaned = cleaned[start : end + 1]
    return json.loads(cleaned)


def _run_with_timeout(fn: Callable[[], Any], timeout_sec: float) -> Any:
    """SDK'nın 429/503 sonsuz retry döngüsüne girmesini daemon thread ile kesin olarak engeller."""
    box: dict[str, Any] = {}

    def _worker() -> None:
        try:
            box["res"] = fn()
        except Exception as exc:
            box["err"] = exc

    t = threading.Thread(target=_worker, daemon=True)
    t.start()
    t.join(timeout=timeout_sec)
    if t.is_alive():
        raise TimeoutError(f"Zaman aşımı (>{timeout_sec:.0f}sn)")
    if "err" in box:
        raise box["err"]
    return box.get("res")


def generate_short_script(source_context: str, mode: str) -> dict:
    """Gemini ile 9 cümlelik (35-40 sn) Shorts senaryosu + 9 ayrı 2D vektör görsel promptu üretir."""
    client = genai.Client(api_key=GEMINI_API_KEY)
    mode_hint = (
        "Tek bir en önemli son dakika haberini 9 vurucu cümlede derinlemesine ve akıcı anlat."
        if mode == "breaking"
        else "Günün en kritik 3 gelişmesini hızlı, akıcı bir akşam özeti olarak tam 9 cümlede anlat (her gelişme ~2 cümle + giriş kancası + kapanış soru ve X CTA)."
    )
    prompt = f"Format: {mode_hint}\n\nHaber Kaynağı:\n{source_context}\n\nYukarıdaki kurallara birebir uyarak JSON çıktısını üret."

    models = list(dict.fromkeys([GEMINI_MODEL, "gemini-3.5-flash-lite", "gemini-4-hydrogen"]))
    last_err: Optional[Exception] = None
    for m in models:
        try:
            interaction = _run_with_timeout(
                lambda m_name=m: client.interactions.create(
                    model=m_name,
                    system_instruction=SCRIPT_SYSTEM_INSTRUCTION,
                    input=prompt,
                    store=False,
                    timeout=20.0,
                ),
                timeout_sec=25.0,
            )
            if interaction and interaction.output_text:
                data = _extract_json(interaction.output_text)
                scenes = data.get("scenes", [])
                if isinstance(scenes, list) and len(scenes) == 9:
                    logger.info("9 sahnelik Shorts senaryosu üretildi (%s): %s", m, data.get("youtube_title"))
                    return data
                logger.warning("Model %d sahne döndürdü (9 bekleniyordu), tekrar deneniyor.", len(scenes))
        except Exception as exc:
            last_err = exc
            logger.warning("Senaryo üretim hatası (%s): %s", m, exc)

    raise RuntimeError(f"9 sahnelik Shorts senaryosu üretilemedi: {last_err}")


def _wav_duration(path: Path) -> float:
    with wave.open(str(path), "rb") as wf:
        return wf.getnframes() / float(wf.getframerate())


def synthesize_full_narration(sentences: list[str], out_wav: Path) -> float:
    """
    Tüm 9 cümleyi TEK BİR Google Gemini TTS (Sadaltager) isteğiyle seslendirir:
    - Baştan sona %100 tek tutarlı ses ve doğal akış (Tek Ses Garantisi)
    - 9 ayrı istek yerine 1 istek -> ücretsiz 3 RPM kotasına asla takılmaz!
    """
    full_text = " ".join(s.strip() for s in sentences if s.strip())
    client = genai.Client(api_key=GEMINI_API_KEY, http_options={"api_version": "v1beta"})

    last_err: Optional[Exception] = None
    for tts_model in (TTS_MODEL, "gemini-3.8-flash-lite-tts"):
        try:
            interaction = _run_with_timeout(
                lambda m=tts_model: client.interactions.create(
                    model=m,
                    input=[
                        {
                            "type": "user_input",
                            "content": [
                                {
                                    "type": "text",
                                    "text": full_text,
                                    "annotations": [
                                        {
                                            "type": "speech_metadata",
                                            "style": "authoritative, crisp, energetic Turkish documentary news anchor, steady broadcast pacing",
                                        }
                                    ],
                                }
                            ],
                        }
                    ],
                    response_format={"type": "audio"},
                    generation_config={"speech_config": [{"voice": TTS_VOICE}]},
                    store=False,
                    timeout=35.0,
                ),
                timeout_sec=40.0,
            )
            if interaction and interaction.output_audio and interaction.output_audio.data:
                raw_wav = out_wav.with_name("raw_tts.wav")
                raw_wav.write_bytes(base64.b64decode(interaction.output_audio.data))
                # İlk yarım saniye kuralı (0.18s): Kayıt başındaki nefes/sessizliği kırp
                try:
                    subprocess.run(
                        [
                            "ffmpeg", "-y", "-loglevel", "error",
                            "-i", str(raw_wav),
                            "-af", "silenceremove=start_periods=1:start_silence=0.04:start_threshold=-42dB",
                            str(out_wav),
                        ],
                        check=True,
                    )
                except Exception:
                    out_wav.write_bytes(raw_wav.read_bytes())
                dur = _wav_duration(out_wav)
                logger.info("Tek parça Sadaltager TTS tamamlandı (%s, %.1f sn, başlangıç sessizliği kırpıldı).", tts_model, dur)
                return dur
        except Exception as exc:
            last_err = exc
            logger.warning("TTS hatası (%s), yedeğe geçiliyor: %s", tts_model, exc)

    raise RuntimeError(f"Sadaltager TTS seslendirme başarısız: {last_err}")


def _generate_vector_infographic_fallback(scene_idx: int, out_img: Path) -> Path:
    """
    AI görsel kotası (429) doluysa her sahne (0..8) için birbirinden TAMAMEN FARKLI
    2D vektör & infografik belgesel sahnesi (1080x1920) çizer — hiçbir sahne tekrarlanmaz.
    """
    w, h = 1080, 1920
    palettes = [
        ((12, 18, 34), (230, 57, 70), (245, 158, 11)),   # 0: Hook Crimson
        ((10, 24, 34), (16, 185, 129), (56, 189, 248)),  # 1: Market Emerald
        ((18, 16, 36), (139, 92, 246), (236, 72, 153)),  # 2: Deep Indigo
        ((24, 18, 14), (245, 158, 11), (239, 68, 68)),   # 3: Warm Parchment Amber
        ((10, 22, 36), (59, 130, 246), (34, 211, 238)),  # 4: Tech Cyan
        ((20, 14, 24), (249, 115, 22), (250, 204, 21)),  # 5: Impact Orange
        ((12, 26, 28), (20, 184, 166), (163, 230, 53)),  # 6: Data Teal
        ((24, 14, 20), (244, 63, 94), (251, 146, 60)),   # 7: Debate Rose
        ((8, 14, 26), (230, 57, 70), (248, 250, 252)),   # 8: CTA Brand
    ]
    bg, acc1, acc2 = palettes[scene_idx % len(palettes)]
    img = Image.new("RGB", (w, h), bg)
    draw = ImageDraw.Draw(img)

    # Arka plan gradyan + infografik grid
    for y in range(0, h, 4):
        t = y / float(h)
        c = (
            min(255, int(bg[0] + 18 * t)),
            min(255, int(bg[1] + 22 * t)),
            min(255, int(bg[2] + 32 * t)),
        )
        draw.rectangle([(0, y), (w, y + 4)], fill=c)

    for gx in range(60, w, 60):
        draw.line([(gx, 320), (gx, 1480)], fill=(bg[0] + 22, bg[1] + 28, bg[2] + 42), width=1)
    for gy in range(360, 1480, 60):
        draw.line([(60, gy), (w - 60, gy)], fill=(bg[0] + 22, bg[1] + 28, bg[2] + 42), width=1)

    # Her sahneye özel farklı 2D vektör infografik diyagram (9 ayrı kompozisyon)
    cx, cy = w // 2, 920
    kind = scene_idx % 9
    if kind == 0:
        # Radar / Son Dakika dalga halkaları
        for r in range(380, 60, -65):
            draw.ellipse([(cx - r, cy - r), (cx + r, cy + r)], outline=acc1, width=6)
        draw.ellipse([(cx - 48, cy - 48), (cx + 48, cy + 48)], fill=acc1)
    elif kind == 1:
        # Yükselen bar grafiği + trend oku
        bars = [180, 260, 220, 340, 440, 520]
        for i, bh in enumerate(bars):
            x0 = 150 + i * 135
            draw.rounded_rectangle([(x0, 1220 - bh), (x0 + 88, 1220)], radius=12, fill=acc1 if i < 4 else acc2)
        draw.line([(170, 980), (420, 880), (680, 760), (900, 620)], fill=(255, 255, 255), width=8)
    elif kind == 2:
        # Dairesel pasta / halka infografik
        draw.pieslice([(cx - 300, cy - 300), (cx + 300, cy + 300)], 0, 210, fill=acc1)
        draw.pieslice([(cx - 300, cy - 300), (cx + 300, cy + 300)], 210, 315, fill=acc2)
        draw.pieslice([(cx - 300, cy - 300), (cx + 300, cy + 300)], 315, 360, fill=(248, 250, 252))
        draw.ellipse([(cx - 145, cy - 145), (cx + 145, cy + 145)], fill=bg)
    elif kind == 3:
        # İki sütunlu karşılaştırma piktogramı
        draw.rounded_rectangle([(120, 640), (490, 1180)], radius=24, fill=(bg[0] + 24, bg[1] + 30, bg[2] + 44), outline=acc1, width=5)
        draw.rounded_rectangle([(590, 640), (960, 1180)], radius=24, fill=(bg[0] + 24, bg[1] + 30, bg[2] + 44), outline=acc2, width=5)
        for row in range(4):
            draw.rounded_rectangle([(170, 720 + row * 100), (440, 775 + row * 100)], radius=10, fill=acc1)
            draw.rounded_rectangle([(640, 720 + row * 100), (910, 775 + row * 100)], radius=10, fill=acc2)
    elif kind == 4:
        # Ağ / düğüm bağlantı diyagramı (teknoloji / veri)
        pts = [(cx, 620), (240, 860), (840, 860), (300, 1180), (780, 1180), (cx, 920)]
        for p1 in pts:
            for p2 in pts:
                if p1 != p2:
                    draw.line([p1, p2], fill=(acc1[0] // 2, acc1[1] // 2, acc1[2] // 2), width=3)
        for idx, (px, py) in enumerate(pts):
            r = 56 if idx == 5 else 38
            draw.ellipse([(px - r, py - r), (px + r, py + r)], fill=acc2 if idx == 5 else acc1, outline=(255, 255, 255), width=4)
    elif kind == 5:
        # Yatay ilerleme / etki çubukları
        widths = [760, 620, 840, 510]
        for i, bw in enumerate(widths):
            yy = 660 + i * 140
            draw.rounded_rectangle([(120, yy), (960, yy + 68)], radius=16, fill=(bg[0] + 20, bg[1] + 26, bg[2] + 38))
            draw.rounded_rectangle([(120, yy), (120 + bw, yy + 68)], radius=16, fill=acc1 if i % 2 == 0 else acc2)
    elif kind == 6:
        # Kartografik izohips halkaları + pusula gülü
        for r in range(360, 60, -50):
            draw.ellipse([(cx - r, cy - r * 0.72), (cx + r, cy + r * 0.72)], outline=acc1, width=3)
        draw.polygon([(cx, cy - 170), (cx + 42, cy), (cx, cy + 170), (cx - 42, cy)], fill=acc2)
        draw.polygon([(cx - 170, cy), (cx, cy - 42), (cx + 170, cy), (cx, cy + 42)], fill=acc1)
    elif kind == 7:
        # İkilem / terazi karar metaforu
        draw.line([(200, 860), (880, 860)], fill=(248, 250, 252), width=10)
        draw.line([(cx, 660), (cx, 1220)], fill=(248, 250, 252), width=10)
        draw.ellipse([(150, 890), (350, 1090)], fill=acc1)
        draw.ellipse([(730, 890), (930, 1090)], fill=acc2)
    else:
        # Kapanış marka / X takip çağrı çerçevesi
        draw.rounded_rectangle([(140, 660), (940, 1180)], radius=36, fill=(14, 22, 38), outline=acc1, width=8)
        draw.ellipse([(cx - 110, cy - 110), (cx + 110, cy + 110)], fill=acc1)
        draw.polygon([(cx - 35, cy - 55), (cx + 60, cy), (cx - 35, cy + 55)], fill=(255, 255, 255))

    img.save(out_img, format="PNG")
    return out_img


_image_quota_exhausted = False
_last_pollinations_ts = 0.0


_OFFTOPIC_NOISE_WORDS = {
    "hockey", "ice hockey", "basketball", "baseball", "rugby", "cricket", "tennis",
    "golf", "volleyball", "boxing", "wrestling", "swimming", "cycling", "marathon",
    "selfie", "wedding", "bride", "groom", "birthday", "cosplay", "anime", "manga",
    "concert", "festival", "tattoo", "graffiti", "kitten", "puppy", "cat", "dog",
    "bird", "flower", "garden", "insect", "butterfly", "mushroom", "beach", "bikini",
    "portrait of", "model", "fashion", "statue", "sculpture", "painting", "drawing",
}


def _is_photo_relevant(title: str, tags: list[str], query: str) -> bool:
    """
    Aday fotoğrafın başlık ve etiketlerinin sorguyla GERÇEKTEN alakalı olduğunu doğrular.
    Alakasız Flickr/Openverse gürültüsünü (ör. ekonomi haberinde buz hokeyi) %100 eler.
    """
    q_words = [
        w for w in re.findall(r"[a-z]{3,}", query.lower())
        if w not in {"the", "and", "for", "with", "from", "versus", "photo", "image", "picture"}
    ]
    if not q_words:
        return False

    haystack = (title + " " + " ".join(tags)).lower()
    # Sorguda geçmeyen alakasız gürültü kelimesi varsa anında reddet
    q_lower = query.lower()
    for bad in _OFFTOPIC_NOISE_WORDS:
        if bad in haystack and bad not in q_lower:
            return False

    # Sorgudaki anahtar kelimelerden en az 2'si (veya 1 kelimelik sorguda 1'i) başlık/etikette geçmeli
    needed = min(2, len(q_words))
    hits = sum(1 for w in q_words if re.search(rf"\b{re.escape(w)}", haystack))
    return hits >= needed


def _fetch_openverse_photo(query: str, out_img: Path, used_urls: set[str]) -> Optional[Path]:
    """Openverse API üzerinden YALNIZCA başlık+etiket doğrulamasından geçen gerçek HD fotoğrafları çeker."""
    if not query:
        return None
    try:
        resp = requests.get(
            "https://api.openverse.org/v1/images/",
            headers={"User-Agent": "HaberExeBot/1.0 (https://github.com/Kyspai/x-news-bot)"},
            params={"q": query, "category": "photograph", "extension": "jpg", "page_size": 15},
            timeout=12,
        )
        if resp.status_code != 200:
            return None
        for item in resp.json().get("results", []):
            img_url = item.get("url") or ""
            if not img_url or img_url in used_urls:
                continue
            title = str(item.get("title") or "")
            raw_tags = item.get("tags") or []
            tags = [str(t.get("name") if isinstance(t, dict) else t) for t in raw_tags]
            if not _is_photo_relevant(title, tags, query):
                continue
            w = int(item.get("width") or 0)
            h = int(item.get("height") or 0)
            if w and h and (w < 640 or h < 400):
                continue
            try:
                dl = requests.get(img_url, headers={"User-Agent": USER_AGENT}, timeout=12)
                if dl.status_code == 200 and len(dl.content) > 35_000:
                    im = Image.open(io.BytesIO(dl.content))
                    if im.size[0] >= 640 and im.size[1] >= 400:
                        im.convert("RGB").save(out_img, format="PNG")
                        used_urls.add(img_url)
                        logger.info("Openverse doğrulandı (%s) -> '%s'", query, title[:60])
                        return out_img
            except Exception:
                continue
    except Exception as exc:
        logger.debug("Openverse fotoğrafı alınamadı (%s): %s", query, exc)
    return None


def _fetch_pexels_vertical_video(query: str, out_mp4: Path, used_ids: set[int]) -> Optional[Path]:
    """Pexels API (ücretsiz) üzerinden 9:16 dikey HD B-roll hareketli video indirir."""
    if not PEXELS_API_KEY or not query:
        return None
    try:
        resp = requests.get(
            "https://api.pexels.com/videos/search",
            headers={"Authorization": PEXELS_API_KEY, "User-Agent": USER_AGENT},
            params={"query": query, "orientation": "portrait", "per_page": 6, "size": "medium"},
            timeout=15,
        )
        if resp.status_code != 200:
            return None
        for vid in resp.json().get("videos", []):
            vid_id = int(vid.get("id") or 0)
            if vid_id in used_ids:
                continue
            files = sorted(
                vid.get("video_files", []),
                key=lambda f: int(f.get("height") or 0),
                reverse=True,
            )
            chosen = next(
                (f for f in files if f.get("file_type") == "video/mp4" and 720 <= int(f.get("height") or 0) <= 1920),
                None,
            ) or next((f for f in files if f.get("file_type") == "video/mp4"), None)
            if not chosen or not chosen.get("link"):
                continue
            dl = requests.get(chosen["link"], headers={"User-Agent": USER_AGENT}, timeout=30)
            if dl.status_code == 200 and len(dl.content) > 80_000:
                out_mp4.write_bytes(dl.content)
                used_ids.add(vid_id)
                return out_mp4
    except Exception as exc:
        logger.debug("Pexels B-roll alınamadı (%s): %s", query, exc)
    return None


def _fetch_wikimedia_photo(query: str, out_img: Path, used_urls: set[str]) -> Optional[Path]:
    """Wikimedia Commons (sıfır API key, ücretsiz) üzerinden gerçek HD editoryal fotoğraf çeker."""
    if not query:
        return None
    try:
        resp = requests.get(
            "https://commons.wikimedia.org/w/api.php",
            headers={"User-Agent": "HaberExeBot/1.0 (https://github.com/Kyspai/x-news-bot)"},
            params={
                "action": "query",
                "generator": "search",
                "gsrnamespace": 6,
                "gsrsearch": f"{query} filetype:bitmap",
                "gsrlimit": 6,
                "prop": "imageinfo",
                "iiprop": "url|size|mime",
                "iiurlwidth": 1200,
                "format": "json",
            },
            timeout=12,
        )
        if resp.status_code != 200:
            return None
        pages = resp.json().get("query", {}).get("pages", {})
        for page in pages.values():
            page_title = str(page.get("title") or "")
            if not _is_photo_relevant(page_title, [], query):
                continue
            infos = page.get("imageinfo") or []
            if not infos:
                continue
            info = infos[0]
            mime = (info.get("mime") or "").lower()
            if mime not in ("image/jpeg", "image/png"):
                continue
            img_url = info.get("thumburl") or info.get("url")
            if not img_url or img_url in used_urls:
                continue
            dl = requests.get(img_url, headers={"User-Agent": USER_AGENT}, timeout=15)
            if dl.status_code == 200 and len(dl.content) > 30_000:
                im = Image.open(io.BytesIO(dl.content))
                if im.size[0] >= 600 and im.size[1] >= 400:
                    im.convert("RGB").save(out_img, format="PNG")
                    used_urls.add(img_url)
                    return out_img
    except Exception as exc:
        logger.debug("Wikimedia fotoğrafı alınamadı (%s): %s", query, exc)
    return None


def _fetch_pollinations_flux(prompt: str, out_img: Path, seed: int) -> Optional[Path]:
    """
    Pollinations.ai ücretsiz FLUX motoru ile 9:16 (768x1344) yüksek kaliteli
    2D editoryal belgesel / infografik illüstrasyon üretir ($0, billing gerektirmez).
    Ardışık isteklerde 429 hız limitine takılmamak için 6 saniyelik akıllı bekleme uygular.
    """
    global _last_pollinations_ts
    encoded = urllib.parse.quote(prompt[:420], safe="")
    endpoints = [
        f"https://image.pollinations.ai/prompt/{encoded}?model=flux&width=768&height=1344&seed={seed}&nologo=true&enhance=true",
        f"https://image.pollinations.ai/prompt/{encoded}?model=turbo&width=768&height=1344&seed={seed}&nologo=true",
    ]
    headers = {"User-Agent": USER_AGENT}
    for attempt in range(2):
        elapsed = time.time() - _last_pollinations_ts
        if _last_pollinations_ts > 0 and elapsed < 6.0:
            time.sleep(6.0 - elapsed)
        url = endpoints[min(attempt, len(endpoints) - 1)]
        try:
            _last_pollinations_ts = time.time()
            resp = requests.get(url, headers=headers, timeout=45)
            if resp.status_code == 200 and len(resp.content) > 25_000:
                img = Image.open(io.BytesIO(resp.content))
                if img.size[0] >= 512 and img.size[1] >= 768:
                    img.convert("RGB").save(out_img, format="PNG")
                    return out_img
            logger.info("Pollinations HTTP %d (deneme %d), tekrar deneniyor...", resp.status_code, attempt + 1)
            time.sleep(5.0)
        except Exception as exc:
            logger.warning("Pollinations FLUX denemesi başarısız (deneme %d): %s", attempt + 1, exc)
            time.sleep(4.0)
    return None


def generate_scene_media(
    visual_prompt: str,
    stock_query: str,
    character_lock: str,
    scene_idx: int,
    work_dir: Path,
    used_pexels: set[int],
    used_wiki: set[str],
    hero_photo_url: Optional[str] = None,
) -> tuple[Path, bool]:
    """
    Çoklu Görsel Yönetmen (Multi-Engine Visual Director):
    1. Sahne 1 Hook: Varsa haberin kendi gerçek HD fotoğrafı
    2. Tekil/ara sahneler (1, 3, 5, 7): Pexels 9:16 dikey hareketli HD B-roll (PEXELS_API_KEY varsa),
       yoksa Openverse / Wikimedia Commons gerçek HD editoryal fotoğraf ($0, anahtarsız)
    3. Ana sahneler (0, 2, 4, 6, 8) + yedek: Pollinations.ai FLUX 2D editoryal belgesel illüstrasyonu ($0)
    4. Yedek: Wikimedia Commons / Openverse gerçek fotoğraf -> Gemini Nano Banana 2.1 -> 2D vektör infografik
    """
    global _image_quota_exhausted
    out_img = work_dir / f"scene_{scene_idx:02d}.png"
    out_vid = work_dir / f"scene_{scene_idx:02d}.mp4"

    # 0) Sahne 9 (Kapanış CTA): Her zaman gerçek @HaberExe X profil sayfası ekran görüntüsü!
    if scene_idx == 8:
        profile_ss = Path(__file__).resolve().parent.parent / "assets" / "haber_exe_profile_ss.png"
        if profile_ss.exists():
            im = Image.open(profile_ss).convert("RGB")
            im.save(out_img, format="PNG")
            logger.info("Sahne 9/9: Gerçek @HaberExe X profil ekran görüntüsü kullanıldı (%dx%d).", im.size[0], im.size[1])
            return out_img, False

    # 1) Sahne 1 (Hook): Haberin gerçek HD fotoğrafı varsa ilk karede anında güven/dikkat yaratır
    if scene_idx == 0 and hero_photo_url:
        try:
            r = requests.get(hero_photo_url, headers={"User-Agent": USER_AGENT}, timeout=12)
            if r.status_code == 200 and len(r.content) > 30_000:
                im = Image.open(io.BytesIO(r.content))
                if im.size[0] >= 720 and im.size[1] >= 400:
                    im.convert("RGB").save(out_img, format="PNG")
                    logger.info("Sahne 1/9: Haberin gerçek HD fotoğrafı kullanıldı (%dx%d).", im.size[0], im.size[1])
                    return out_img, False
        except Exception:
            pass

    # 2) Çeşitlilik ritmi: Sahne 2, 4, 6, 8 (index 1, 3, 5, 7) için önce hareketli B-roll veya gerçek HD fotoğraf
    if stock_query and scene_idx in (1, 3, 5, 7):
        if PEXELS_API_KEY:
            vid_path = _fetch_pexels_vertical_video(stock_query, out_vid, used_pexels)
            if vid_path:
                logger.info("Sahne %d/9: Pexels 9:16 HD hareketli B-roll indirildi (%s).", scene_idx + 1, stock_query)
                return vid_path, True
        ov_path = _fetch_openverse_photo(stock_query, out_img, used_wiki)
        if ov_path:
            logger.info("Sahne %d/9: Openverse HD editoryal fotoğrafı kullanıldı (%s).", scene_idx + 1, stock_query)
            return ov_path, False
        wiki_path = _fetch_wikimedia_photo(stock_query, out_img, used_wiki)
        if wiki_path:
            logger.info("Sahne %d/9: Wikimedia Commons HD fotoğrafı kullanıldı (%s).", scene_idx + 1, stock_query)
            return wiki_path, False

    # 3) Pollinations FLUX ($0, yüksek kaliteli 2D editoryal belgesel illüstrasyonu)
    char_clause = (
        f" Consistent character: {character_lock}."
        if character_lock and character_lock.lower() != "none"
        else ""
    )
    full_prompt = (
        f"{visual_prompt.strip()}.{char_clause} "
        "Vox and Kurzgesagt style 2D editorial vector documentary illustration, dramatic cinematic lighting, "
        "rich navy blue, crimson red and warm gold accents, detailed modern flat illustration, vertical 9:16 poster composition, "
        "no text, no letters, no numbers, no watermark"
    )
    seed = random.randint(1000, 999999) + scene_idx * 37
    flux_path = _fetch_pollinations_flux(full_prompt, out_img, seed=seed)
    if flux_path:
        logger.info("Sahne %d/9: Pollinations FLUX illüstrasyonu üretildi!", scene_idx + 1)
        return flux_path, False

    # 4) Yedek: Openverse / Wikimedia Commons gerçek editoryal fotoğraf ($0, API key gerekmez)
    if stock_query:
        ov_path = _fetch_openverse_photo(stock_query, out_img, used_wiki)
        if ov_path:
            logger.info("Sahne %d/9: Openverse HD fotoğrafı kullanıldı (%s).", scene_idx + 1, stock_query)
            return ov_path, False
        wiki_path = _fetch_wikimedia_photo(stock_query, out_img, used_wiki)
        if wiki_path:
            logger.info("Sahne %d/9: Wikimedia Commons HD fotoğrafı kullanıldı (%s).", scene_idx + 1, stock_query)
            return wiki_path, False

    # 5) Yedek: Gemini Nano Banana 2.1
    if not _image_quota_exhausted:
        client = genai.Client(api_key=GEMINI_API_KEY)
        for model_name in (IMAGE_MODEL_PRIMARY, IMAGE_MODEL_BACKUP):
            try:
                interaction = _run_with_timeout(
                    lambda m_name=model_name: client.interactions.create(
                        model=m_name,
                        input=full_prompt,
                        response_format={
                            "type": "image",
                            "aspect_ratio": "9:16",
                            "image_size": "1K",
                        },
                        store=False,
                        timeout=18.0,
                    ),
                    timeout_sec=22.0,
                )
                if interaction and interaction.output_image and interaction.output_image.data:
                    out_img.write_bytes(base64.b64decode(interaction.output_image.data))
                    return out_img, False
            except Exception as exc:
                logger.warning("Gemini görsel hatası (%s): %s", model_name, exc)
        _image_quota_exhausted = True

    logger.info("Yedek 2D vektör infografik çiziliyor (sahne %d).", scene_idx + 1)
    return _generate_vector_infographic_fallback(scene_idx, out_img), False


def _ass_time(seconds: float) -> str:
    cs_total = max(0, int(round(seconds * 100)))
    h = cs_total // 360000
    m = (cs_total % 360000) // 6000
    s = (cs_total % 6000) // 100
    cs = cs_total % 100
    return f"{h}:{m:02d}:{s:02d}.{cs:02d}"


def _ass_escape(text: str) -> str:
    return text.replace("\\", "\\\\").replace("{", "\\{").replace("}", "\\}")


def _wrap_karaoke_words(words: list[str], max_chars_per_line: int = 24) -> list[list[str]]:
    """Uzun cümleleri 1080px ekrana taşmadan, dengeli 2-3 satıra böler."""
    lines: list[list[str]] = []
    current: list[str] = []
    cur_len = 0
    for w in words:
        add_len = len(w) + (1 if current else 0)
        if current and cur_len + add_len > max_chars_per_line:
            lines.append(current)
            current = [w]
            cur_len = len(w)
        else:
            current.append(w)
            cur_len += add_len
    if current:
        lines.append(current)
    return lines


def _build_ass_subtitles(scenes: list[SceneAsset], ass_path: Path) -> None:
    """
    - Üst başlık kartı: yaylanan (spring overshoot) pop-up animasyonu
    - Alt altyazı: kelime kelime parlayan karaoke serif (DejaVu Serif) sesle birebir senkron,
      ekrana tam sığan akıllı satır kırma (WrapStyle: 0 + dengeli \\N kırılımı)
    """
    header = """[Script Info]
ScriptType: v4.00+
PlayResX: 1080
PlayResY: 1920
WrapStyle: 0
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Brand,DejaVu Sans,32,&H00FFFFFF,&H00FFFFFF,&H004639E6,&H00000000,-1,0,0,0,100,100,3,0,3,14,0,8,70,70,88,1
Style: CardTitle,DejaVu Serif,50,&H00FFFFFF,&H00FFFFFF,&H00120C08,&H90000000,-1,0,0,0,100,100,1,0,1,4,3,8,85,85,175,1
Style: Karaoke,DejaVu Serif,52,&H001BBDF5,&H00FFFFFF,&H00100A06,&HA0000000,-1,0,0,0,100,100,0,0,1,4,3,2,95,95,215,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    events: list[str] = []
    total_dur = sum(s.duration_sec for s in scenes)
    events.append(
        f"Dialogue: 2,{_ass_time(0)},{_ass_time(total_dur)},Brand,,0,0,0,,● HABER.EXE  |  @HaberExe"
    )

    cursor = 0.0
    for sc in scenes:
        start_t = cursor
        end_t = cursor + sc.duration_sec

        # 1. Yaylanan (spring overshoot) pop-up sahne başlığı
        spring_tag = (
            r"{\fscx0\fscy0\t(0,170,\fscx114\fscy114)\t(170,290,\fscx97\fscy97)\t(290,380,\fscx100\fscy100)}"
        )
        title_clean = _ass_escape(sc.card_title.upper())
        events.append(
            f"Dialogue: 2,{_ass_time(start_t)},{_ass_time(end_t)},CardTitle,,0,0,0,,{spring_tag}{title_clean}"
        )

        # 2. Kelime kelime parlayan karaoke serif altyazı (satır taşması engelli + karakter ağırlıklı senkron)
        words = sc.sentence.strip().split()
        if words:
            total_weight = sum(max(2, len(w)) for w in words)
            usable_cs = max(20, int(round((sc.duration_sec - 0.12) * 100)))
            wrapped_lines = _wrap_karaoke_words(words, max_chars_per_line=24)
            formatted_lines: list[str] = []
            for line_words in wrapped_lines:
                line_parts = []
                for w in line_words:
                    w_cs = max(8, int(round(usable_cs * (max(2, len(w)) / float(total_weight)))))
                    line_parts.append(f"{{\\kf{w_cs}}}{_ass_escape(w)}")
                formatted_lines.append(" ".join(line_parts))
            karaoke_line = r"\N".join(formatted_lines)
            events.append(
                f"Dialogue: 3,{_ass_time(start_t)},{_ass_time(end_t)},Karaoke,,0,0,0,,{karaoke_line}"
            )

        cursor = end_t

    ass_path.write_text(header + "\n".join(events) + "\n", encoding="utf-8")


def _prepare_wide_editorial_frame(src_img: Path, out_img: Path) -> Path:
    """
    Fotoğrafları kesip tanınmaz hale getirmeden 9:16 (1620x2880 supersampled) editoryal
    sahne çerçevesine yerleştirir:
    - Yatay/kare fotoğraflar: Arkada koyu bulanık editoryal zemin, ortada fotoğrafın TAMAMI
      (hiç kırpılmadan, geniş açıdan net görülecek şekilde) ince çerçeve ve gölgeyle.
    - Dikey 9:16 illüstrasyonlar: Kenarları kaybetmeden tam kadraj.
    """
    cw, ch = 1620, 2880
    im = Image.open(src_img).convert("RGB")
    iw, ih = im.size
    aspect = iw / float(max(1, ih))

    if aspect >= 0.78:
        # Yatay veya kare gerçek fotoğraf -> Koyu bulanık fon + ortada TAM geniş fotoğraf
        scale_bg = max(cw / iw, ch / ih)
        bg = im.resize((int(iw * scale_bg), int(ih * scale_bg)), Image.Resampling.LANCZOS)
        left = (bg.width - cw) // 2
        top = (bg.height - ch) // 2
        bg = bg.crop((left, top, left + cw, top + ch))
        bg = bg.filter(ImageFilter.GaussianBlur(radius=42))
        bg = ImageEnhance.Brightness(bg).enhance(0.34)

        # Ana fotoğrafı kenarlardan boşluk bırakarak TAMAMEN sığdır (hiç kırpma yok!)
        max_fw = int(cw * 0.94)
        max_fh = int(ch * 0.56)
        fit_scale = min(max_fw / iw, max_fh / ih)
        fw, fh = max(1, int(iw * fit_scale)), max(1, int(ih * fit_scale))
        fg = im.resize((fw, fh), Image.Resampling.LANCZOS)

        # Üst başlık ile alt altyazı arasındaki temiz orta alana yerleştir
        px = (cw - fw) // 2
        py = int(ch * 0.47) - fh // 2

        # Hafif derinlik gölgesi + ince editoryal çerçeve
        draw = ImageDraw.Draw(bg)
        draw.rounded_rectangle(
            [(px - 8, py - 8), (px + fw + 8, py + fh + 8)],
            radius=18,
            fill=(10, 14, 24),
            outline=(255, 255, 255),
            width=3,
        )
        bg.paste(fg, (px, py))
        bg.save(out_img, format="PNG")
    else:
        # Zaten dikey 9:16 görsel (FLUX illüstrasyon / vektör) -> Hafif kırpmasız tam kadraj
        scale = max(cw / iw, ch / ih)
        rs = im.resize((int(iw * scale), int(ih * scale)), Image.Resampling.LANCZOS)
        left = (rs.width - cw) // 2
        top = (rs.height - ch) // 2
        rs.crop((left, top, left + cw, top + ch)).save(out_img, format="PNG")

    return out_img


def render_short_video(scenes: list[SceneAsset], full_audio_wav: Path, work_dir: Path, out_mp4: Path) -> float:
    """9 ayrı sahneyi tek parça Sadaltager sesi ve ASS yaylanan başlık + karaoke altyazıyla 1080x1920 MP4 yapar."""
    segment_paths: list[Path] = []

    for sc in scenes:
        seg_out = work_dir / f"seg_{sc.index:02d}.mp4"
        frames = max(30, int(round(sc.duration_sec * 30)))
        if sc.is_video:
            vf = (
                "scale=1080:1920:force_original_aspect_ratio=increase,"
                "crop=1080:1920,fps=30,"
                "drawbox=x=0:y=0:w=1080:h=320:color=black@0.48:t=fill,"
                "drawbox=x=0:y=1450:w=1080:h=470:color=black@0.62:t=fill"
            )
            cmd = [
                "ffmpeg", "-y", "-loglevel", "error",
                "-stream_loop", "-1", "-i", str(sc.media_path),
                "-vf", vf,
                "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p",
                "-t", f"{sc.duration_sec:.3f}",
                "-an",
                str(seg_out),
            ]
        else:
            # 1) Geniş açılı editoryal 1620x2880 (1.5x) çerçeveye oturt (kırpma/bozulma yok)
            framed_img = work_dir / f"framed_{sc.index:02d}.png"
            _prepare_wide_editorial_frame(sc.media_path, framed_img)

            # 2) Titremesiz (zero-shake) çok yumuşak, uzaktan başlayan yavaş zoom (1.00 -> 1.07)
            # Not: -loop 1 KULLANILMAZ (zoompan tek kareden d={frames} adet pürüzsüz kare üretir).
            vf = (
                "scale=2160:3840:flags=lanczos,"
                f"zoompan=z='1.0+0.07*(on/{frames})':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={frames}:s=1080x1920:fps=30,"
                "drawbox=x=0:y=0:w=1080:h=320:color=black@0.48:t=fill,"
                "drawbox=x=0:y=1450:w=1080:h=470:color=black@0.62:t=fill"
            )
            cmd = [
                "ffmpeg", "-y", "-loglevel", "error",
                "-i", str(framed_img),
                "-vf", vf,
                "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p",
                "-t", f"{sc.duration_sec:.3f}",
                "-an",
                str(seg_out),
            ]
        subprocess.run(cmd, check=True)
        segment_paths.append(seg_out)

    # 9 sessiz video sahnesini birleştir
    concat_file = work_dir / "concat.txt"
    concat_file.write_text(
        "\n".join(f"file '{p.as_posix()}'" for p in segment_paths) + "\n",
        encoding="utf-8",
    )
    raw_video = work_dir / "raw_video.mp4"
    subprocess.run(
        [
            "ffmpeg", "-y", "-loglevel", "error",
            "-f", "concat", "-safe", "0", "-i", str(concat_file),
            "-c", "copy", str(raw_video),
        ],
        check=True,
    )

    # Yaylanan pop-up başlık + karaoke serif altyazıyı yak ve tek parça Sadaltager sesini ekle
    ass_path = work_dir / "subtitles.ass"
    _build_ass_subtitles(scenes, ass_path)

    ass_escaped = ass_path.as_posix().replace(":", "\\:")
    subprocess.run(
        [
            "ffmpeg", "-y", "-loglevel", "error",
            "-i", str(raw_video),
            "-i", str(full_audio_wav),
            "-vf", f"ass='{ass_escaped}'",
            "-c:v", "libx264", "-preset", "medium", "-crf", "19", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "192k", "-ar", "44100", "-ac", "2",
            "-shortest",
            "-movflags", "+faststart",
            str(out_mp4),
        ],
        check=True,
    )
    return sum(s.duration_sec for s in scenes)


def build_news_short(
    source_context: str,
    mode: str,
    work_dir: Path,
    out_mp4: Path,
    hero_photo_url: Optional[str] = None,
) -> ShortPackage:
    """Baştan sona 9 cümlelik (çoklu görsel/video motoru + tek Sadaltager TTS + karaoke MP4) Shorts üretir."""
    work_dir.mkdir(parents=True, exist_ok=True)
    out_mp4.parent.mkdir(parents=True, exist_ok=True)

    script = generate_short_script(source_context, mode)
    character_lock = str(script.get("character_lock") or "none")
    raw_scenes = script["scenes"][:9]

    # 1. Tek parça Sadaltager TTS (3 RPM kotasına takılmaz, %100 tek ses tutarlılığı)
    full_wav = work_dir / "narration_full.wav"
    total_audio_dur = synthesize_full_narration([sc["sentence"] for sc in raw_scenes], full_wav)

    # Her cümleye konuşma ağırlığına (karakter + noktalama) göre hassas süre dağıt
    weights = [max(10, len(sc["sentence"].strip()) + 6) for sc in raw_scenes]
    total_w = float(sum(weights))

    used_pexels: set[int] = set()
    used_wiki: set[str] = set()
    assets: list[SceneAsset] = []
    for i, sc in enumerate(raw_scenes):
        dur = total_audio_dur * (weights[i] / total_w)
        media_path, is_video = generate_scene_media(
            visual_prompt=sc["visual_prompt"],
            stock_query=str(sc.get("stock_query") or ""),
            character_lock=character_lock,
            scene_idx=i,
            work_dir=work_dir,
            used_pexels=used_pexels,
            used_wiki=used_wiki,
            hero_photo_url=hero_photo_url if i == 0 else None,
        )
        logger.info("Sahne %d/9 hazır (%.2fs | %s): %s", i + 1, dur, "video" if is_video else "görsel", sc["card_title"])
        assets.append(
            SceneAsset(
                index=i,
                sentence=sc["sentence"],
                card_title=sc["card_title"],
                visual_prompt=sc["visual_prompt"],
                audio_path=full_wav,
                media_path=media_path,
                is_video=is_video,
                duration_sec=dur,
            )
        )
    total_dur = render_short_video(assets, full_wav, work_dir, out_mp4)
    logger.info("HABER.EXE Shorts videosu hazır! Süre: %.1f sn -> %s", total_dur, out_mp4)

    title = str(script.get("youtube_title") or "HABER.EXE Son Dakika #Shorts").strip()[:95]
    if "#Shorts" not in title and "#shorts" not in title:
        title = f"{title[:86].rstrip()} #Shorts"

    desc = str(script.get("youtube_description") or "").strip()
    if "x.com/HaberExe" not in desc:
        desc = f"{desc}\n\n⚡ Anlık tüm son dakika haberleri X'te: https://x.com/HaberExe\n#Shorts #SonDakika #Gündem #HaberExe"

    tags = [str(t).strip() for t in (script.get("youtube_tags") or []) if str(t).strip()][:12]
    return ShortPackage(
        video_path=out_mp4,
        title=title,
        description=desc,
        tags=tags,
        total_duration=total_dur,
    )
