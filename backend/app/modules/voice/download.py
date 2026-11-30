"""Fetch speech models (speech-to-text + voices) into MODELS_DIR.

Usage:  python -m app.modules.voice.download [--all]
Without --all only the default languages are fetched; others download lazily on first use.
"""
from __future__ import annotations

import argparse
import logging
import os
import sys
import urllib.request
from pathlib import Path

log = logging.getLogger("voice.download")

PIPER_BASE = "https://huggingface.co/rhasspy/piper-voices/resolve/main"

# language code -> voice id (path is derived from the id)
VOICES: dict[str, str] = {
    "en": "en_US-amy-medium",
    "hi": "hi_IN-priyamvada-medium",
    "ta": "ta_IN-google-medium",
    "te": "te_IN-padmavathi-medium",
    "ml": "ml_IN-meera-medium",
    "kn": "kn_IN-google-medium",
    "mr": "mr_IN-google-medium",
    "gu": "gu_IN-google-medium",
}
DEFAULT_LANGS = ("en", "hi", "ta")


def models_dir() -> Path:
    return Path(os.environ.get("MODELS_DIR", "/models"))


def voice_paths(voice_id: str) -> tuple[Path, Path]:
    base = models_dir() / "piper" / voice_id
    return base.with_suffix(".onnx"), base.with_suffix(".onnx.json")


def _voice_url(voice_id: str, suffix: str) -> str:
    lang_region, name, quality = voice_id.split("-", 2)
    lang = lang_region.split("_")[0]
    return f"{PIPER_BASE}/{lang}/{lang_region}/{name}/{quality}/{voice_id}{suffix}"


def _fetch(url: str, dest: Path) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(dest.suffix + ".part")
    log.info("downloading %s", url)
    with urllib.request.urlopen(url, timeout=60) as resp, open(tmp, "wb") as fh:
        while chunk := resp.read(1 << 20):
            fh.write(chunk)
    tmp.replace(dest)


def ensure_voice(lang: str) -> tuple[Path, Path]:
    """Download the voice for `lang` if missing and return (model, config) paths."""
    voice_id = VOICES.get(lang) or VOICES["en"]
    model, config = voice_paths(voice_id)
    if not config.exists():
        _fetch(_voice_url(voice_id, ".onnx.json"), config)
    if not model.exists():
        _fetch(_voice_url(voice_id, ".onnx"), model)
    return model, config


def ensure_stt(model_size: str) -> str:
    """Download the speech-to-text model; returns local path."""
    from faster_whisper.utils import download_model

    target = models_dir() / "whisper" / model_size
    if (target / "model.bin").exists():
        return str(target)
    log.info("downloading speech-to-text model %s", model_size)
    return download_model(model_size, output_dir=str(target))


def main() -> int:
    """Best-effort: a failed download is logged and retried lazily at runtime, never fatal."""
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    parser = argparse.ArgumentParser()
    parser.add_argument("--all", action="store_true", help="fetch every supported voice")
    parser.add_argument("--stt-model", default=os.environ.get("STT_MODEL", "base"))
    args = parser.parse_args()

    failures = 0
    try:
        ensure_stt(args.stt_model)
    except Exception as exc:  # network / disk issues must not block start-up
        failures += 1
        log.warning("speech-to-text model not downloaded (%s); will retry on first use", exc)
    for lang in (VOICES if args.all else DEFAULT_LANGS):
        try:
            ensure_voice(lang)
        except Exception as exc:
            failures += 1
            log.warning("voice for %s not downloaded (%s); will retry on first use", lang, exc)
    log.info("speech models ready in %s (%d warnings)", models_dir(), failures)
    return 0


if __name__ == "__main__":
    sys.exit(main())
