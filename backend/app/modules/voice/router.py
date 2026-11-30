from __future__ import annotations

from fastapi import APIRouter, File, Form, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, Field

from app.core.deps import CurrentUser
from app.core.errors import AppError, bad_request
from app.core.ratelimit import hit
from app.modules.india.catalog import LANGUAGES
from app.modules.voice import service

router = APIRouter(prefix="/voice", tags=["voice"])
MAX_AUDIO = 8 * 1024 * 1024


class SpeakRequest(BaseModel):
    text: str = Field(min_length=1, max_length=2000)
    language: str | None = Field(default=None, max_length=8)


def _unavailable() -> AppError:
    return AppError(503, "voice_unavailable", "Voice isn't available right now. Please type instead.")


@router.post("/transcribe")
async def transcribe(
    principal: CurrentUser, file: UploadFile = File(...), language: str | None = Form(default=None)
) -> dict:
    await hit(f"stt:{principal.id}", 40, 300)
    data = await file.read(MAX_AUDIO + 1)
    if len(data) > MAX_AUDIO:
        raise bad_request("That recording is too long.")
    if language and language not in LANGUAGES:
        language = None
    try:
        result = await service.transcribe(data, language)
    except service.VoiceUnavailable:
        raise _unavailable() from None
    return result


@router.post("/speak")
async def speak(body: SpeakRequest, principal: CurrentUser) -> Response:
    await hit(f"tts:{principal.id}", 60, 300)
    try:
        audio, lang = await service.synthesize(body.text, body.language)
    except service.VoiceUnavailable:
        raise _unavailable() from None
    return Response(audio, media_type="audio/wav", headers={"Cache-Control": "private, max-age=600", "X-Voice-Language": lang})
