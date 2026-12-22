"""Switching to text must not submit an unfinished microphone turn."""
import uuid
from unittest.mock import AsyncMock

import numpy as np
import pytest

from app.modules.calls.live import LiveCall, RATE


@pytest.mark.asyncio
async def test_switch_to_text_discards_unfinished_speech():
    call = LiveCall(AsyncMock(), uuid.uuid4(), uuid.uuid4())
    await call.on_audio(np.full(RATE // 2, 12000, dtype=np.int16).tobytes())
    assert call.gate.active
    previous = call.utt
    await call.on_control({"type": "discard"})
    assert call.utt > previous and not call.gate.active
    await call.on_control({"type": "flush"})
    assert call.turns.empty()
    await call.on_control({"type": "text", "text": "When is my next hearing?"})
    assert call.turns.get_nowait() == ("text", "When is my next hearing?", call.utt)
