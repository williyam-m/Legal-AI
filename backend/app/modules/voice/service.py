"""Speech-to-text (faster-whisper) and text-to-speech (Piper voices), run off the event loop."""
from __future__ import annotations

import io
import logging
import os
import re
import tempfile
import threading
import wave
from typing import Any

import anyio

from app.core.config import settings
from app.core.text import detect_script_language, speakable
from app.modules.voice.download import VOICES, ensure_stt, ensure_voice

log = logging.getLogger(__name__)

_stt_model: Any = None
_stt_lock = threading.Lock()
_tts_lock = threading.Lock()
_voices: dict[str, Any] = {}


class VoiceUnavailable(Exception):
    pass


def _load_stt() -> Any:
    global _stt_model
    if _stt_model is None:
        from faster_whisper import WhisperModel

        os.environ.setdefault("MODELS_DIR", settings.models_dir)
        path = ensure_stt(settings.stt_model)
        _stt_model = WhisperModel(path, device="cpu", compute_type="int8", cpu_threads=4)
    return _stt_model


def _transcribe_sync(data: bytes, language: str | None) -> dict[str, Any]:
    with tempfile.NamedTemporaryFile(suffix=".audio", delete=True) as fh:
        fh.write(data)
        fh.flush()
        with _stt_lock:
            model = _load_stt()
            segments, info = model.transcribe(
                fh.name, language=language, vad_filter=True, beam_size=1, condition_on_previous_text=False,
            )
            text = " ".join(s.text.strip() for s in segments).strip()
    return {"text": text, "language": info.language, "duration": round(float(info.duration or 0), 1)}


async def transcribe(data: bytes, language: str | None = None) -> dict[str, Any]:
    """Returns {"text", "language", "duration"}; raises VoiceUnavailable if speech models can't load."""
    if not data:
        return {"text": "", "language": language or "en", "duration": 0.0}
    try:
        return await anyio.to_thread.run_sync(_transcribe_sync, data, language)
    except Exception as exc:  # decoding errors, missing model
        log.warning("speech-to-text failed: %s", str(exc)[:200])
        raise VoiceUnavailable(str(exc)) from exc


# Phrases the speech model tends to produce for silence or background noise.
_PHANTOM = {
    "", "you", "thank you", "thanks", "thank you very much", "thanks for watching", "thank you for watching",
    "bye", "okay", "ok", "so", "uh", "um", "hmm", "mm", "please subscribe", "subtitles by the amara org community",
}
SAMPLE_RATE = 16000


def _transcribe_samples_sync(samples: Any, language: str | None, final: bool) -> dict[str, Any]:
    with _stt_lock:
        model = _load_stt()
        segments, info = model.transcribe(
            samples, language=language, vad_filter=True, beam_size=2 if final else 1,
            condition_on_previous_text=False, without_timestamps=True,
        )
        parts = []
        for seg in segments:
            if seg.no_speech_prob > 0.6 and seg.avg_logprob < -0.8:
                continue  # almost certainly noise
            parts.append(seg.text.strip())
    text = " ".join(p for p in parts if p).strip()
    seconds = len(samples) / SAMPLE_RATE
    if seconds < 3 and re.sub(r"[^a-z ]+", "", text.lower()).strip() in _PHANTOM:
        text = ""
    return {"text": text, "language": info.language, "probability": round(float(info.language_probability or 0), 2),
            "duration": round(seconds, 1)}


async def transcribe_samples(samples: Any, language: str | None = None, *, final: bool = True) -> dict[str, Any]:
    """Transcribe 16 kHz mono float32 samples (live speech). Returns {"text", "language", "probability", "duration"}."""
    if samples is None or len(samples) < SAMPLE_RATE * 0.25:
        return {"text": "", "language": language or "en", "probability": 0.0, "duration": 0.0}
    try:
        return await anyio.to_thread.run_sync(_transcribe_samples_sync, samples, language, final)
    except Exception as exc:
        log.warning("live speech-to-text failed: %s", str(exc)[:200])
        raise VoiceUnavailable(str(exc)) from exc


def voice_language(text: str, preferred: str | None = None) -> str:
    lang = detect_script_language(text, default="en")
    if lang == "en" and preferred in VOICES and preferred != "en":
        # Latin-script text is spoken with the English voice; Indic voices need Indic script.
        return "en"
    return lang if lang in VOICES else "en"


def _voice(lang: str) -> Any:
    with _tts_lock:
        if lang not in _voices:
            from piper import PiperVoice

            os.environ.setdefault("MODELS_DIR", settings.models_dir)
            model, config = ensure_voice(lang)
            _voices[lang] = PiperVoice.load(model, config_path=config)
        return _voices[lang]


def _speak_sync(text: str, lang: str) -> bytes:
    voice = _voice(lang)
    buf = io.BytesIO()
    with _tts_lock:
        with wave.open(buf, "wb") as wav:
            voice.synthesize_wav(text, wav)
    return buf.getvalue()


async def synthesize(text: str, lang: str | None = None) -> tuple[bytes, str]:
    """Returns (wav bytes, language used); raises VoiceUnavailable."""
    if not settings.tts_enabled:
        raise VoiceUnavailable("speech output disabled")
    clean = speakable(text)
    if not clean:
        raise VoiceUnavailable("nothing to say")
    lang = lang if lang in VOICES else voice_language(clean)
    try:
        audio = await anyio.to_thread.run_sync(_speak_sync, clean, lang)
    except Exception as exc:
        log.warning("text-to-speech failed (%s): %s", lang, str(exc)[:200])
        if lang != "en":
            try:
                return await anyio.to_thread.run_sync(_speak_sync, clean, "en"), "en"
            except Exception:
                pass
        raise VoiceUnavailable(str(exc)) from exc
    return audio, lang
