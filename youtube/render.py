"""장면 -> 1080x1920 PNG (Pillow).

쇼츠 화면은 오른쪽(좋아요·댓글 버튼, 약 120px)과 아래(제목·채널명, 약 400px)를 앱 UI가 덮어서
숫자는 x 60~940, y 220~1500 안에만 그린다. 상승은 빨강, 하락은 파랑(국내 관례, HTML 리포트와 같음).

한글 폰트: YOUTUBE_FONT_BOLD/YOUTUBE_FONT_REGULAR(경로)가 있으면 그것을, 없으면 macOS
Apple SD Gothic Neo, Linux(GitHub Actions) Noto Sans CJK(apt fonts-noto-cjk) 순으로 찾는다.
"""
from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path
from typing import List, Optional, Tuple

from PIL import Image, ImageDraw, ImageFont

from youtube.script import Row, Scene

WIDTH, HEIGHT = 1080, 1920
LEFT, RIGHT = 60, 940
BODY_TOP, BODY_BOTTOM = 420, 1260
CAPTION_TOP, CAPTION_BOTTOM = 1290, 1490

BG_TOP, BG_BOTTOM = (16, 18, 24), (28, 32, 42)
FG = (236, 237, 240)
MUTED = (150, 153, 165)
ACCENT = (255, 196, 61)
UP, DOWN, FLAT = (255, 92, 98), (82, 156, 255), (190, 192, 200)
ROW_BG = (34, 38, 48)
CAPTION_BG = (0, 0, 0)

# (경로, ttc 인덱스) 후보. Noto Sans CJK ttc의 1번이 한국어(KR) 글꼴이다
BOLD_CANDIDATES = [
    ("/System/Library/Fonts/AppleSDGothicNeo.ttc", 6),
    ("/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc", 1),
    ("/usr/share/fonts/noto-cjk/NotoSansCJK-Bold.ttc", 1),
]
REGULAR_CANDIDATES = [
    ("/System/Library/Fonts/AppleSDGothicNeo.ttc", 2),
    ("/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc", 1),
    ("/usr/share/fonts/noto-cjk/NotoSansCJK-Regular.ttc", 1),
]


def _font_source(env: str, candidates) -> Tuple[str, int]:
    override = os.environ.get(env)
    if override:
        return override, 0
    for path, index in candidates:
        if Path(path).exists():
            return path, index
    raise RuntimeError(
        f"한글 폰트를 찾지 못했습니다. {env}에 폰트 경로를 지정하거나 fonts-noto-cjk를 설치하세요."
    )


@lru_cache(maxsize=None)
def font(size: int, bold: bool = True) -> ImageFont.FreeTypeFont:
    path, index = (_font_source("YOUTUBE_FONT_BOLD", BOLD_CANDIDATES) if bold
                   else _font_source("YOUTUBE_FONT_REGULAR", REGULAR_CANDIDATES))
    return ImageFont.truetype(path, size, index=index)


def _color(direction: int):
    return UP if direction > 0 else DOWN if direction < 0 else FLAT


def _background() -> Image.Image:
    img = Image.new("RGB", (WIDTH, HEIGHT))
    draw = ImageDraw.Draw(img)
    for y in range(HEIGHT):
        t = y / HEIGHT
        draw.line([(0, y), (WIDTH, y)],
                  fill=tuple(int(a + (b - a) * t) for a, b in zip(BG_TOP, BG_BOTTOM)))
    return img


def _fit(draw: ImageDraw.ImageDraw, text: str, size: int, max_width: float, bold=True) -> ImageFont.FreeTypeFont:
    while size > 18 and draw.textlength(text, font=font(size, bold)) > max_width:
        size -= 2
    return font(size, bold)


def _text_right(draw, x: float, y: float, text: str, fnt, fill) -> None:
    draw.text((x - draw.textlength(text, font=fnt), y), text, font=fnt, fill=fill)


def _wrap(draw, text: str, fnt, max_width: float) -> List[str]:
    """한글은 공백이 없어도 줄을 바꿀 수 있어 글자 단위로 채운다(공백 우선)."""
    lines, current = [], ""
    for word in text.split(" "):
        candidate = f"{current} {word}".strip()
        if draw.textlength(candidate, font=fnt) <= max_width:
            current = candidate
            continue
        if current:
            lines.append(current)
        current = ""
        for ch in word:
            if draw.textlength(current + ch, font=fnt) > max_width and current:
                lines.append(current)
                current = ""
            current += ch
    if current:
        lines.append(current)
    return lines


def _header(draw, header: str, index: int, total: int) -> None:
    # 진행 표시: 장면 수만큼 칸을 나눠 지나간 장면을 채운다
    gap, top = 8, 70
    seg = (RIGHT - LEFT - gap * (total - 1)) / total
    for n in range(total):
        x = LEFT + n * (seg + gap)
        draw.rounded_rectangle([x, top, x + seg, top + 8], radius=4,
                               fill=ACCENT if n <= index else (60, 64, 76))
    draw.text((LEFT, 110), header, font=font(40, False), fill=MUTED)


def _table(draw, scene: Scene) -> None:
    rows: List[Row] = scene.rows
    has_note = any(r.note for r in rows)
    note_header = "선물" if scene.key == "us_index" else "시간외"
    columns = (600, 790, RIGHT) if has_note else (700, RIGHT, None)
    head_font = font(30, False)
    _text_right(draw, columns[0], BODY_TOP - 50, "현재가", head_font, MUTED)
    _text_right(draw, columns[1], BODY_TOP - 50, "등락", head_font, MUTED)
    if has_note:
        _text_right(draw, columns[2], BODY_TOP - 50, note_header, head_font, MUTED)

    row_h = min(150, (BODY_BOTTOM - BODY_TOP) / max(len(rows), 1))
    size = int(min(60, row_h * 0.52))
    label_width = (columns[0] - LEFT) - (260 if has_note else 330)
    for n, row in enumerate(rows):
        y = BODY_TOP + n * row_h
        if n % 2 == 0:
            draw.rounded_rectangle([LEFT - 16, y + 2, RIGHT + 16, y + row_h - 2], radius=12, fill=ROW_BG)
        ty = y + (row_h - size) / 2 - size * 0.12
        draw.text((LEFT, ty), row.label, font=_fit(draw, row.label, size, label_width), fill=FG)
        _text_right(draw, columns[0], ty, row.value, _fit(draw, row.value, size, 250), FG)
        _text_right(draw, columns[1], ty, row.change, font(size), _color(row.direction))
        if has_note and row.note:
            note = row.note.rsplit(" ", 1)[-1]  # 세션 이름은 빼고 등락률만
            _text_right(draw, columns[2], ty + size * 0.12, note, font(int(size * 0.8), False),
                        _color(row.note_direction))


def _cards(draw, scene: Scene) -> None:
    """지수처럼 항목이 적은 장면: 항목마다 큰 카드(이름 / 현재가 / 등락 / 선물·시간외)."""
    gap = 36
    card_h = min(380, (BODY_BOTTOM - BODY_TOP + 60 - gap * (len(scene.rows) - 1)) / len(scene.rows))
    for n, row in enumerate(scene.rows):
        top = BODY_TOP - 60 + n * (card_h + gap)
        draw.rounded_rectangle([LEFT - 16, top, RIGHT + 16, top + card_h], radius=24, fill=ROW_BG)
        draw.rounded_rectangle([LEFT - 16, top, LEFT - 4, top + card_h], radius=6, fill=_color(row.direction))
        draw.text((LEFT + 20, top + 30), row.label, font=font(52), fill=MUTED)
        draw.text((LEFT + 20, top + 105), row.value, font=_fit(draw, row.value, 96, 520), fill=FG)
        _text_right(draw, RIGHT - 10, top + 115, row.change, font(80), _color(row.direction))
        if row.note:
            draw.text((LEFT + 20, top + card_h - 80), row.note, font=font(42, False),
                      fill=_color(row.note_direction))


def _lines(draw, scene: Scene) -> None:
    fnt = font(50)
    y = BODY_TOP
    for line in scene.lines:
        for part in _wrap(draw, line, fnt, RIGHT - LEFT - 40):
            draw.text((LEFT + 20, y), part, font=fnt, fill=FG)
            y += 72
        y += 30
        if y > BODY_BOTTOM:
            break


def _caption(draw, text: str) -> None:
    size = 42
    while True:
        fnt = font(size, False)
        lines = _wrap(draw, text, fnt, RIGHT - LEFT - 60)
        line_h = size * 1.4
        if len(lines) * line_h <= CAPTION_BOTTOM - CAPTION_TOP - 40 or size <= 26:
            break
        size -= 2
    height = len(lines) * line_h + 40
    top = CAPTION_TOP
    draw.rounded_rectangle([LEFT - 16, top, RIGHT + 16, top + height], radius=20, fill=CAPTION_BG)
    for n, line in enumerate(lines):
        draw.text((LEFT + 14, top + 20 + n * line_h), line, font=fnt, fill=FG)


def render_scene(scene: Scene, header: str, index: int, total: int,
                 caption: Optional[str] = None) -> Image.Image:
    img = _background()
    draw = ImageDraw.Draw(img, "RGBA")
    _header(draw, header, index, total)
    if scene.big:
        title_font = _fit(draw, scene.title, 120, RIGHT - LEFT)
        tw = draw.textlength(scene.title, font=title_font)
        draw.text(((WIDTH - tw) / 2 - 30, 640), scene.title, font=title_font, fill=FG)
        if scene.subtitle:
            sub_font = _fit(draw, scene.subtitle, 90, RIGHT - LEFT)
            sw = draw.textlength(scene.subtitle, font=sub_font)
            draw.text(((WIDTH - sw) / 2 - 30, 800), scene.subtitle, font=sub_font, fill=ACCENT)
    else:
        draw.text((LEFT, 200), scene.title, font=_fit(draw, scene.title, 80, RIGHT - LEFT), fill=FG)
        if scene.subtitle:
            draw.text((LEFT, 300), scene.subtitle, font=font(38, False), fill=ACCENT)
        if scene.rows and len(scene.rows) <= 3:
            _cards(draw, scene)
        elif scene.rows:
            _table(draw, scene)
        elif scene.lines:
            _lines(draw, scene)
    if caption is None:
        caption = scene.narration
    if caption:
        _caption(draw, caption)
    return img

