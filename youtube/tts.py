"""내레이션 음성 합성 (edge-tts: 마이크로소프트 Edge 읽어주기 신경망 음성, 무료·키 불필요).

비공식 엔드포인트라 막히거나 일시 실패할 수 있어 장면마다 재시도하고, 그래도 실패하면
예외를 올려 그 회차 영상은 만들지 않는다(무음 쇼츠를 올리지 않기 위해).
음성은 YOUTUBE_TTS_VOICE(기본 ko-KR-SunHiNeural), 속도는 YOUTUBE_TTS_RATE(기본 +10%).
"""
from __future__ import annotations

import asyncio
import logging
import os
import re
import time
from pathlib import Path

logger = logging.getLogger(__name__)

DEFAULT_VOICE = "ko-KR-SunHiNeural"
DEFAULT_RATE = "+10%"
RETRY_DELAYS = (3, 10)

_REPLACEMENTS = [
    (re.compile(r"S&P\s?500"), "에스앤피 500"),
    (re.compile(r"\$([\d,]+(?:\.\d+)?)"), r"\1달러"),
    (re.compile(r"(?<![\d.])([+])(?=\d)"), "플러스 "),
    (re.compile(r"(?<![\d.\w])-(?=\d)"), "마이너스 "),
    (re.compile(r"%p"), "퍼센트포인트"),
    (re.compile(r"%"), "퍼센트"),
    (re.compile(r"(\d)bp"), r"\1베이시스포인트"),
    (re.compile(r"\b(\d{1,2})/(\d{1,2})\b"), r"\1월 \2일"),
]


def speakable(text: str) -> str:
    """화면 표기를 TTS가 자연스럽게 읽는 문장으로 바꾼다."""
    for pattern, repl in _REPLACEMENTS:
        text = pattern.sub(repl, text)
    return text


async def _save(text: str, path: Path, voice: str, rate: str) -> None:
    import edge_tts

    await edge_tts.Communicate(text, voice, rate=rate).save(str(path))


def synthesize(text: str, path: Path) -> None:
    voice = os.environ.get("YOUTUBE_TTS_VOICE", DEFAULT_VOICE)
    rate = os.environ.get("YOUTUBE_TTS_RATE", DEFAULT_RATE)
    spoken = speakable(text)
    for delay in (*RETRY_DELAYS, None):
        try:
            asyncio.run(_save(spoken, path, voice, rate))
            if path.exists() and path.stat().st_size > 0:
                return
            raise RuntimeError("빈 음성 파일")
        except Exception as exc:  # noqa: BLE001 - 네트워크·서비스 오류 전반을 재시도
            if delay is None:
                raise RuntimeError(f"음성 합성 실패: {exc}") from exc
            logger.warning("음성 합성 실패, %s초 후 재시도: %s", delay, exc)
            time.sleep(delay)
