"""스냅샷 -> 장면 목록(화면 구성 + 내레이션 대본) + 업로드 제목·설명.

장면 순서: 인트로 -> 미국 지수 -> 국내 지수 -> 금리·환율·원자재 -> 경제지표 발표(있는 날만)
-> 미국 종목 -> 국내 종목 -> 마무리. 종목 장면은 전 종목을 표로 보여주고, 내레이션은
등락 상위·하위만 읽는다(전 종목을 읽으면 쇼츠 길이를 넘는다).

caption은 화면 자막(표기 그대로), narration은 TTS가 읽을 문장이다. 둘은 대부분 같고,
기호·영문 읽기 차이는 tts.speakable()이 맡는다.
"""
from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, field
from typing import List, Optional

WEEKDAYS = "월화수목금토일"
US_INDEX_SYMBOLS = ("^GSPC", "^IXIC")
KR_INDEX_SYMBOLS = ("^KS11", "^KQ11")
# 금리·환율·원자재 장면에 보여줄 지표(순서대로)와 내레이션에서 읽을 지표
RATE_SYMBOLS = ("2 Yr", "10 Yr", "30 Yr", "DX-Y.NYB", "CL=F", "BZ=F", "GC=F", "SI=F", "HG=F", "PL=F")
RATE_NARRATION_SYMBOLS = ("10 Yr", "DX-Y.NYB", "CL=F", "GC=F")
RATE_LABELS = {
    "DX-Y.NYB": "달러 인덱스", "CL=F": "WTI 유가", "BZ=F": "브렌트유",
    "GC=F": "금", "SI=F": "은", "HG=F": "구리", "PL=F": "백금",
}
TOP_N = 2  # 종목 장면 내레이션에서 읽는 상승·하락 종목 수
DISCLAIMER = "투자 권유가 아니며, 투자 판단의 책임은 본인에게 있습니다."


@dataclass
class Row:
    label: str
    value: str
    change: str
    direction: int  # 1 상승 / -1 하락 / 0 보합·없음
    note: str = ""  # 시간외·선물 등 보조 정보
    note_direction: int = 0


@dataclass
class Scene:
    key: str
    title: str
    narration: str
    subtitle: str = ""
    rows: List[Row] = field(default_factory=list)
    lines: List[str] = field(default_factory=list)  # 표 대신 문장 목록(경제지표)
    big: bool = False  # 인트로·마무리처럼 큰 글자 한 화면


def topic(word: str) -> str:
    """주제 조사 은/는. 한글은 받침, 숫자·영문은 읽는 소리 기준(500=오백 -> 은, SK -> 는)."""
    last = word.rstrip(" )")[-1:]
    if "가" <= last <= "힣":
        return word + ("은" if (ord(last) - 0xAC00) % 28 else "는")
    if last.isdigit():
        return word + ("은" if last in "013678" else "는")
    return word + ("은" if last.upper() in "LMN" else "는")


def _direction(value: float) -> int:
    if round(value, 2) > 0:
        return 1
    if round(value, 2) < 0:
        return -1
    return 0


def report_time(snapshot: dict) -> dt.datetime:
    return dt.datetime.fromisoformat(snapshot["generated_at"])


def slot_name(moment: dt.datetime) -> str:
    """리포트 시각(08:00/17:00/21:30 KST)에 맞춘 구분."""
    if 5 <= moment.hour < 12:
        return "아침"
    if 12 <= moment.hour < 19:
        return "오후"
    return "저녁"


def date_text(moment: dt.datetime) -> str:
    return f"{moment.month}/{moment.day}({WEEKDAYS[moment.weekday()]})"


def format_price(value: float, unit: str) -> str:
    if unit == "원":
        return f"{value:,.0f}원"
    if unit == "$":
        return f"${value:,.2f}"
    return f"{value:,.2f}"


def _move(change_pct: float) -> str:
    """내레이션용 등락 표현: '0.52% 상승'."""
    if round(change_pct, 2) == 0:
        return "보합"
    return f"{abs(change_pct):.2f}% {'상승' if change_pct > 0 else '하락'}"


def _item_row(item: dict) -> Row:
    ext = item.get("extended")
    note, note_dir = "", 0
    if ext:
        note = f"{ext['label']} {ext['change_pct']:+.2f}%"
        note_dir = _direction(ext["change_pct"])
    return Row(
        label=item["name"],
        value=format_price(item["price"], item["unit"]),
        change=f"{item['change_pct']:+.2f}%",
        direction=_direction(item["change_pct"]),
        note=note,
        note_direction=note_dir,
    )


def _pick(items: List[dict], symbols) -> List[dict]:
    by_symbol = {i["symbol"]: i for i in items}
    return [by_symbol[s] for s in symbols if s in by_symbol]


def _index_scene(key: str, title: str, items: List[dict], with_futures: bool) -> Optional[Scene]:
    if not items:
        return None
    parts = [f"{topic(i['name'])} {_move(i['change_pct'])}한 {i['price']:,.2f}" for i in items]
    narration = ", ".join(parts) + "입니다."
    if with_futures:
        futures = [i for i in items if i.get("extended")]
        if futures:
            narration += " 장 마감 후 " + ", ".join(
                f"{topic(i['extended']['label'])} {_move(i['extended']['change_pct'])}" for i in futures
            ) + " 중입니다."
    return Scene(key=key, title=title, narration=narration, rows=[_item_row(i) for i in items])


def _rate_label(rate: dict) -> str:
    return RATE_LABELS.get(rate["symbol"], rate["name"])


def _rate_row(rate: dict) -> Row:
    if rate["unit"] == "%":
        value = f"{rate['value']:.2f}%"
        change = f"{rate['change_bp']:+.0f}bp"
    else:
        value = format_price(rate["value"], rate["unit"])
        change = f"{rate['change_pct']:+.2f}%"
    return Row(label=_rate_label(rate), value=value, change=change,
               direction=_direction(rate["value"] - rate["prev"]))


def _rate_sentence(rate: dict) -> str:
    if rate["unit"] == "%":
        bp = round(rate["change_bp"])
        move = "보합" if bp == 0 else f"{abs(bp)}bp {'상승' if bp > 0 else '하락'}"
        return f"{_rate_label(rate)} 금리는 {rate['value']:.2f}%로 {move}"
    return f"{topic(_rate_label(rate))} {_move(rate['change_pct'])}"


def _rates_scene(rates: List[dict]) -> Optional[Scene]:
    shown = _pick(rates, RATE_SYMBOLS) or rates
    if not shown:
        return None
    said = _pick(rates, RATE_NARRATION_SYMBOLS)
    narration = ", ".join(_rate_sentence(r) for r in said) + "입니다." if said else "금리와 원자재 시세입니다."
    return Scene(key="rates", title="금리 · 달러 · 원자재", narration=narration,
                 rows=[_rate_row(r) for r in shown])


def _stock_scene(key: str, title: str, items: List[dict]) -> Optional[Scene]:
    if not items:
        return None
    ordered = sorted(items, key=lambda i: i["change_pct"], reverse=True)
    gainers = [i for i in ordered if round(i["change_pct"], 2) > 0][:TOP_N]
    losers = [i for i in reversed(ordered) if round(i["change_pct"], 2) < 0][:TOP_N]
    sentences = []
    if gainers:
        sentences.append(", ".join(f"{i['name']} {abs(i['change_pct']):.1f}%" for i in gainers) + " 상승")
    if losers:
        sentences.append(", ".join(f"{i['name']} {abs(i['change_pct']):.1f}%" for i in losers) + " 하락")
    narration = (f"{topic(title)} " + ", ".join(sentences) + "입니다.") if sentences else f"{topic(title)} 보합권입니다."
    return Scene(key=key, title=title, narration=narration, rows=[_item_row(i) for i in ordered])


def build_scenes(snapshot: dict) -> List[Scene]:
    moment = report_time(snapshot)
    slot = slot_name(moment)
    indices = snapshot.get("indices", [])
    scenes = [
        Scene(key="intro", title=f"{date_text(moment)} {slot}", subtitle="주식 브리핑", big=True,
              narration=f"{moment.month}월 {moment.day}일 {WEEKDAYS[moment.weekday()]}요일 {slot} 주식 브리핑입니다."),
        _index_scene("us_index", "미국 지수", _pick(indices, US_INDEX_SYMBOLS), with_futures=True),
        _index_scene("kr_index", "국내 지수", _pick(indices, KR_INDEX_SYMBOLS), with_futures=False),
        _rates_scene(snapshot.get("rates", [])),
    ]
    for n, event in enumerate(snapshot.get("events", [])):
        scenes.append(Scene(key=f"event{n}", title=event["title"], subtitle=event.get("subtitle", ""),
                            lines=event["lines"], narration=event.get("narration") or event["title"]))
    scenes += [
        _stock_scene("us_stocks", "미국 주요종목", snapshot.get("us_stocks", [])),
        _stock_scene("kr_stocks", "국내 주요종목", snapshot.get("kr_stocks", [])),
        Scene(key="outro", title="상세 리포트는", subtitle="설명란 링크에서", big=True,
              narration="자세한 내용은 설명란의 리포트 링크에서 확인하세요. " + DISCLAIMER),
    ]
    return [s for s in scenes if s is not None]


def video_title(snapshot: dict) -> str:
    moment = report_time(snapshot)
    by_symbol = {i["symbol"]: i for i in snapshot.get("indices", [])}
    moves = " ".join(
        f"{by_symbol[s]['name']} {by_symbol[s]['change_pct']:+.1f}%"
        for s in ("^KS11", "^IXIC") if s in by_symbol
    )
    title = f"{date_text(moment)} {slot_name(moment)} 증시 브리핑"
    if moves:
        title += f" | {moves}"
    return (title + " #Shorts")[:100]  # 유튜브 제목 최대 100자


def video_description(snapshot: dict, scenes: List[Scene]) -> str:
    lines = [video_title(snapshot).replace(" #Shorts", ""), ""]
    for scene in scenes:
        if scene.big:
            continue
        lines.append(f"[{scene.title}] {scene.narration}")
    if snapshot.get("report_url"):
        lines += ["", f"상세 리포트: {snapshot['report_url']}"]
    lines += ["", f"※ {DISCLAIMER} 자동 생성된 영상이며 음성은 AI 합성입니다.",
              "데이터: Yahoo Finance, KRX, CNBC, FRED 등 (지연·오류가 있을 수 있음)", "", "#Shorts #주식 #증시 #미국주식"]
    # 유튜브 설명 최대 5,000바이트. '<' '>'는 거부된다
    text = "\n".join(lines).replace("<", "(").replace(">", ")")
    while len(text.encode("utf-8")) > 4900:
        text = text[:-100]
    return text
