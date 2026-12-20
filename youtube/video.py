"""장면 PNG + 음성 -> 세로 mp4 (ffmpeg).

장면마다 [그림 고정 + 음성 + 끝 여백] 조각을 같은 코덱 설정으로 만든 뒤 concat으로 이어 붙인다.
"""
from __future__ import annotations

import subprocess
from pathlib import Path
from typing import List, Tuple

FPS = 30
TAIL_SECONDS = 0.6  # 장면 사이 숨 고르기
MAX_SECONDS = 175  # 쇼츠 상한 3분, 여유를 둔다


def _run(args: List[str]) -> str:
    result = subprocess.run(args, capture_output=True, text=True)
    if result.returncode != 0:
        raise RuntimeError(f"{args[0]} 실패: {result.stderr[-2000:]}")
    return result.stdout


def audio_duration(path: Path) -> float:
    out = _run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                "-of", "default=noprint_wrappers=1:nokey=1", str(path)])
    return float(out.strip())


def _segment(image: Path, audio: Path, duration: float, out: Path) -> None:
    _run([
        "ffmpeg", "-y", "-loglevel", "error",
        "-loop", "1", "-framerate", str(FPS), "-i", str(image),
        "-i", str(audio),
        "-filter_complex", "[1:a]apad,aresample=44100,aformat=channel_layouts=stereo[a]",
        "-map", "0:v", "-map", "[a]", "-t", f"{duration:.3f}",
        "-c:v", "libx264", "-preset", "medium", "-tune", "stillimage", "-pix_fmt", "yuv420p",
        "-r", str(FPS), "-c:a", "aac", "-b:a", "160k",
        str(out),
    ])


def assemble(parts: List[Tuple[Path, Path]], out: Path, workdir: Path) -> float:
    """(그림, 음성) 목록을 이어 붙여 out에 저장하고 전체 길이(초)를 돌려준다."""
    segments, total = [], 0.0
    for n, (image, audio) in enumerate(parts):
        duration = audio_duration(audio) + TAIL_SECONDS
        segment = workdir / f"seg{n:02d}.mp4"
        _segment(image, audio, duration, segment)
        segments.append(segment)
        total += duration
    if total > MAX_SECONDS:
        raise RuntimeError(f"영상 길이 {total:.0f}초가 쇼츠 상한을 넘습니다")
    listing = workdir / "segments.txt"
    listing.write_text("".join(f"file '{s.resolve()}'\n" for s in segments), encoding="utf-8")
    _run(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(listing),
          "-c", "copy", "-movflags", "+faststart", str(out)])
    return total
