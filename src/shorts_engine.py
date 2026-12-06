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
import json
import logging
import re
import subprocess
import wave
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from google import genai

from config import GEMINI_API_KEY, GEMINI_MODEL

logger = logging.getLogger(__name__)

TTS_MODEL = "gemini-3.8-flash-tts"
TTS_VOICE = "Sadaltager"
IMAGE_MODEL_PRIMARY = "gemini-nano-banana-2.1"
IMAGE_MODEL_BACKUP = "gemini-3.1-flash-lite-image"

SCRIPT_SYSTEM_INSTRUCTION = """Sen viral Türkçe haber Shorts/Reels senaristisin (HABER.EXE kanalı).
Verilen haber(ler)den 35-40 saniyelik, yüksek izlenme tutma oranına (%90+) sahip, TAM 9 VURUCU CÜMLELİK bir dikey video senaryosu yazacaksın.

ZORUNLU KURALLAR:
1. `scenes` dizisi KESİNLİKLE tam 9 öğe içermelidir (ne 8 ne 10).
2. Her cümle (`sentence`) kısa, akıcı, konuşma diline uygun ve 7-13 kelime arasında olmalıdır (toplam süre 32-44 saniye hedeflenir).
   - 1. cümle: İlk 2 saniyede kaydırmayı durduran çarpıcı rakam/olay kancası.
   - 2-7. cümleler: Somut veriler, kararlar, etkiler (bilgi uydurma).
   - 8. cümle: İzleyiciyi yoruma çeken kısa, tarafsız soru.
   - 9. cümle: "Anlık son dakika gelişmeleri için X'te HaberExe'yi takip etmeyi unutma." (veya çok yakın doğal X yönlendirmesi).
3. Her sahne için `card_title` (2-4 kelimelik büyük harfli kısa başlık, ör. "ASGARİ ÜCRET MASADA") yaz.
4. Her sahne için `visual_prompt` (İngilizce) yaz:
   - Stil: Modern 2D editorial vector & infographic documentary illustration (clean flat vector shapes, subtle parchment/dark-slate infographic textures, crisp diagrams, pictograms, stylized 2D characters, symbolic metaphors).
   - 9 sahnenin TAMAMI birbirinden görsel olarak FARKLI kompozisyonlarda olmalı (aynı sahne tekrarlanamaz).
   - Harita gerekiyorsa gerçekçi kartografik kıyı şeritleri, izohips çizgileri ve pusula gülü belirt.
   - Görselin içine HİÇBİR YAZI/METİN KOYMA ("no text, no letters, no numbers, no watermark").
   - Eğer aynı insan/yetkili birden fazla sahnede geçiyorsa `character_lock` alanındaki tam aynı 2D karakter tasarımını koru.
5. Sadece geçerli saf JSON döndür (markdown kod bloğu ekleme).

JSON Şeması:
{
  "youtube_title": "Çarpıcı Türkçe Başlık (max 80 karakter) #Shorts",
  "youtube_description": "Kısa özet + https://x.com/HaberExe takip çağrısı + hashtagler",
  "youtube_tags": ["haber", "gündem", "son dakika", "shorts", "haberexe"],
  "character_lock": "none veya tutarlı 2D karakter tanımı",
  "scenes": [
    {
      "sentence": "Türkçe konuşma cümlesi",
      "card_title": "KISA BAŞLIK",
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
    image_path: Path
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


def generate_short_script(source_context: str, mode: str) -> dict:
    """Gemini ile 9 cümlelik (35-40 sn) Shorts senaryosu + 9 ayrı 2D vektör görsel promptu üretir."""
    client = genai.Client(api_key=GEMINI_API_KEY)
    mode_hint = (
        "Tek bir en önemli son dakika haberini 9 vurucu cümlede derinlemesine ve akıcı anlat."
        if mode == "breaking"
        else "Günün en kritik 3 gelişmesini hızlı, akıcı bir akşam özeti olarak tam 9 cümlede anlat (her gelişme ~2 cümle + giriş kancası + kapanış soru ve X CTA)."
    )
    prompt = f"Format: {mode_hint}\n\nHaber Kaynağı:\n{source_context}\n\nYukarıdaki kurallara birebir uyarak JSON çıktısını üret."

    models = list(dict.fromkeys(["gemini-4-hydrogen", GEMINI_MODEL, "gemini-3.5-flash-lite"]))
    last_err: Optional[Exception] = None
    for m in models:
        try:
            interaction = client.interactions.create(
                model=m,
                system_instruction=SCRIPT_SYSTEM_INSTRUCTION,
                input=prompt,
                store=False,
                timeout=35.0,
            )
            if interaction.output_text:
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


def synthesize_sentence_tts(sentence: str, out_wav: Path) -> float:
    """Google Gemini TTS (Sadaltager) ile tek ses garantili WAV seslendirme üretir."""
    client = genai.Client(api_key=GEMINI_API_KEY, http_options={"api_version": "v1beta"})
    interaction = client.interactions.create(
        model=TTS_MODEL,
        input=[
            {
                "type": "user_input",
                "content": [
                    {
                        "type": "text",
                        "text": sentence.strip(),
                        "annotations": [
                            {
                                "type": "speech_metadata",
                                "style": "authoritative, crisp, energetic Turkish documentary news anchor",
                            }
                        ],
                    }
                ],
            }
        ],
        response_format={"type": "audio"},
        generation_config={"speech_config": [{"voice": TTS_VOICE}]},
        store=False,
        timeout=45.0,
    )
    if not interaction.output_audio or not interaction.output_audio.data:
        raise RuntimeError(f"TTS ses verisi boş döndü: {sentence[:40]}")

    out_wav.write_bytes(base64.b64decode(interaction.output_audio.data))
    return _wav_duration(out_wav)


def generate_scene_image(visual_prompt: str, character_lock: str, out_img: Path) -> Path:
    """Nano Banana 2.1 ile her cümleye özel 9:16 2D vektör & infografik sahne üretir."""
    client = genai.Client(api_key=GEMINI_API_KEY)
    char_clause = (
        f" Consistent recurring character design: {character_lock}."
        if character_lock and character_lock.lower() != "none"
        else ""
    )
    full_prompt = (
        f"{visual_prompt.strip()}.{char_clause} "
        "Style: crisp 2D editorial vector & infographic documentary art, rich dark-navy and warm parchment accents, "
        "bold clean silhouettes, cinematic studio lighting, vertical 9:16 framing with breathing room at top and bottom. "
        "STRICTLY NO TEXT, NO LETTERS, NO NUMBERS, NO WATERMARKS anywhere in the image."
    )

    for model_name in (IMAGE_MODEL_PRIMARY, IMAGE_MODEL_BACKUP):
        try:
            interaction = client.interactions.create(
                model=model_name,
                input=full_prompt,
                response_format={
                    "type": "image",
                    "aspect_ratio": "9:16",
                    "image_size": "1K",
                },
                store=False,
                timeout=60.0,
            )
            if interaction.output_image and interaction.output_image.data:
                out_img.write_bytes(base64.b64decode(interaction.output_image.data))
                return out_img
        except Exception as exc:
            logger.warning("Görsel üretim hatası (%s): %s", model_name, exc)

    raise RuntimeError(f"Sahne görseli üretilemedi: {visual_prompt[:50]}")


def _ass_time(seconds: float) -> str:
    cs_total = max(0, int(round(seconds * 100)))
    h = cs_total // 360000
    m = (cs_total % 360000) // 6000
    s = (cs_total % 6000) // 100
    cs = cs_total % 100
    return f"{h}:{m:02d}:{s:02d}.{cs:02d}"


def _ass_escape(text: str) -> str:
    return text.replace("\\", "\\\\").replace("{", "\\{").replace("}", "\\}")


def _build_ass_subtitles(scenes: list[SceneAsset], ass_path: Path) -> None:
    """
    - Üst başlık kartı: yaylanan (spring overshoot) pop-up animasyonu
    - Alt altyazı: kelime kelime parlayan karaoke serif (DejaVu Serif) sesle birebir senkron
    """
    header = """[Script Info]
ScriptType: v4.00+
PlayResX: 1080
PlayResY: 1920
WrapStyle: 2
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Brand,DejaVu Sans,34,&H00FFFFFF,&H00FFFFFF,&H004639E6,&H00000000,-1,0,0,0,100,100,3,0,3,14,0,8,60,60,95,1
Style: CardTitle,DejaVu Serif,60,&H00FFFFFF,&H00FFFFFF,&H00120C08,&H90000000,-1,0,0,0,100,100,1,0,1,4,3,8,70,70,185,1
Style: Karaoke,DejaVu Serif,64,&H001BBDF5,&H00FFFFFF,&H00100A06,&HA0000000,-1,0,0,0,100,100,0,0,1,5,3,2,75,75,260,1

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

        # 2. Kelime kelime parlayan karaoke serif altyazı (karakter ağırlıklı hassas senkron)
        words = sc.sentence.strip().split()
        if words:
            total_weight = sum(max(2, len(w)) for w in words)
            usable_cs = max(20, int(round((sc.duration_sec - 0.12) * 100)))
            karaoke_parts = []
            for w in words:
                w_cs = max(8, int(round(usable_cs * (max(2, len(w)) / float(total_weight)))))
                karaoke_parts.append(f"{{\\kf{w_cs}}}{_ass_escape(w)}")
            karaoke_line = " ".join(karaoke_parts)
            events.append(
                f"Dialogue: 3,{_ass_time(start_t)},{_ass_time(end_t)},Karaoke,,0,0,0,,{karaoke_line}"
            )

        cursor = end_t

    ass_path.write_text(header + "\n".join(events) + "\n", encoding="utf-8")


def render_short_video(scenes: list[SceneAsset], work_dir: Path, out_mp4: Path) -> float:
    """9 sahneyi yumuşak zoom hareketi, tek Sadaltager sesi ve ASS karaoke altyazıyla 1080x1920 MP4 yapar."""
    segment_paths: list[Path] = []

    for sc in scenes:
        seg_out = work_dir / f"seg_{sc.index:02d}.mp4"
        frames = max(30, int(round(sc.duration_sec * 30)))
        # Her sahnede hafif sinematik Ken Burns yakınlaştırma + alt/üst okunurluk karartması
        vf = (
            "scale=1240:2204:force_original_aspect_ratio=increase,"
            "crop=1240:2204,"
            f"zoompan=z='min(zoom+0.0012,1.12)':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={frames}:s=1080x1920:fps=30,"
            "drawbox=x=0:y=0:w=1080:h=340:color=black@0.48:t=fill,"
            "drawbox=x=0:y=1420:w=1080:h=500:color=black@0.58:t=fill"
        )
        cmd = [
            "ffmpeg", "-y", "-loglevel", "error",
            "-loop", "1", "-i", str(sc.image_path),
            "-i", str(sc.audio_path),
            "-vf", vf,
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "192k", "-ar", "44100", "-ac", "2",
            "-t", f"{sc.duration_sec:.3f}",
            "-shortest",
            str(seg_out),
        ]
        subprocess.run(cmd, check=True)
        segment_paths.append(seg_out)

    # 9 sahneyi birleştir
    concat_file = work_dir / "concat.txt"
    concat_file.write_text(
        "\n".join(f"file '{p.as_posix()}'" for p in segment_paths) + "\n",
        encoding="utf-8",
    )
    raw_concat = work_dir / "raw_concat.mp4"
    subprocess.run(
        [
            "ffmpeg", "-y", "-loglevel", "error",
            "-f", "concat", "-safe", "0", "-i", str(concat_file),
            "-c", "copy", str(raw_concat),
        ],
        check=True,
    )

    # Yaylanan pop-up başlık + karaoke serif altyazıyı yak
    ass_path = work_dir / "subtitles.ass"
    _build_ass_subtitles(scenes, ass_path)

    # FFmpeg subtitles filtresi için yolu güvenle kaçışla
    ass_escaped = ass_path.as_posix().replace(":", "\\:")
    subprocess.run(
        [
            "ffmpeg", "-y", "-loglevel", "error",
            "-i", str(raw_concat),
            "-vf", f"ass='{ass_escaped}'",
            "-c:v", "libx264", "-preset", "medium", "-crf", "19", "-pix_fmt", "yuv420p",
            "-c:a", "copy",
            "-movflags", "+faststart",
            str(out_mp4),
        ],
        check=True,
    )
    return sum(s.duration_sec for s in scenes)


def build_news_short(source_context: str, mode: str, work_dir: Path, out_mp4: Path) -> ShortPackage:
    """Baştan sona 9 cümlelik (9 görsel + tek Sadaltager TTS + karaoke MP4) Shorts üretir."""
    work_dir.mkdir(parents=True, exist_ok=True)
    out_mp4.parent.mkdir(parents=True, exist_ok=True)

    script = generate_short_script(source_context, mode)
    character_lock = str(script.get("character_lock") or "none")
    raw_scenes = script["scenes"][:9]

    def _produce_one(idx: int, sc: dict) -> SceneAsset:
        wav_path = work_dir / f"voice_{idx:02d}.wav"
        img_path = work_dir / f"scene_{idx:02d}.png"
        duration = synthesize_sentence_tts(sc["sentence"], wav_path)
        generate_scene_image(sc["visual_prompt"], character_lock, img_path)
        logger.info("Sahne %d/9 hazır (%.2fs): %s", idx + 1, duration, sc["card_title"])
        return SceneAsset(
            index=idx,
            sentence=sc["sentence"],
            card_title=sc["card_title"],
            visual_prompt=sc["visual_prompt"],
            audio_path=wav_path,
            image_path=img_path,
            duration_sec=duration,
        )

    assets: list[SceneAsset] = []
    with ThreadPoolExecutor(max_workers=3) as pool:
        futures = [pool.submit(_produce_one, i, sc) for i, sc in enumerate(raw_scenes)]
        for fut in as_completed(futures):
            assets.append(fut.result())

    assets.sort(key=lambda a: a.index)
    total_dur = render_short_video(assets, work_dir, out_mp4)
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
