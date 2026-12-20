"""리포트 데이터 스냅샷(JSON). 쇼츠 영상은 이 파일만 읽어 만든다.

src/main.py가 REPORT_SNAPSHOT_FILE이 설정돼 있으면 리포트를 만든 직후 이 형식으로 저장한다
(GitHub Actions에선 runner.temp). 데이터를 다시 조회하지 않아 영상 숫자가 리포트·카카오 요약과
같고, 영상 생성 쪽은 pandas·외부 조회 없이 동작한다.

영상은 공개 채널에 올라가므로 시세·등락·발표치 같은 사실만 담고, 적정주가·매매 신호는 넣지 않는다.

물가·실업수당·미시간대 지표는 리포트에 카드가 있는 날(release_phase가 정한 발표 전후)에만
events에 들어간다. 각 event는 화면용 줄(lines)과 내레이션 문장(narration)을 함께 가진다.
"""
from __future__ import annotations

import datetime as dt
import json
from pathlib import Path
from typing import List, Optional

from youtube.script import topic

KST = dt.timezone(dt.timedelta(hours=9))
MICHIGAN_KINDS = {"prelim": "속보치", "final": "확정치"}


def _item(item) -> dict:
    ext = item.extended
    return {
        "name": item.name,
        "symbol": item.symbol,
        "price": float(item.current_price),
        "unit": item.unit,
        "change_pct": float(item.change_pct),
        "extended": None if ext is None else {
            "label": ext.label,
            "change_pct": float(ext.change_pct),
            "price": None if ext.price is None else float(ext.price),
        },
    }


def _rate(ind) -> dict:
    return {
        "name": ind.name,
        "symbol": ind.symbol,
        "value": float(ind.value),
        "prev": float(ind.prev),
        "unit": ind.unit,
        "change_pct": float(ind.change_pct),
        "change_bp": float(ind.change_bp),
    }


def _vs(actual, consensus, digits: int = 1) -> str:
    """발표치가 예상치 대비 상회/하회/부합 (src/html_report.py _vs_consensus와 같은 규칙)."""
    if actual is None or consensus is None:
        return ""
    diff = round(actual, digits) - round(consensus, digits)
    if abs(diff) < 10 ** -(digits + 3):
        return "부합"
    return "상회" if diff > 0 else "하회"


def _pct(value) -> str:
    return "-" if value is None else f"{value:+.1f}%"


def _kst(moment: dt.datetime) -> str:
    return f"{moment.astimezone(KST):%m/%d %H:%M}"


def inflation_event(ind) -> Optional[dict]:
    if ind.phase == "preview" and ind.upcoming:
        up = ind.upcoming
        lines, said = [], []
        for line in ind.lines:
            consensus = up.consensus_mom.get(line.label)
            lines.append(f"{line.label} 전월비 예상 {_pct(consensus)} (직전 {_pct(line.mom)})")
            if consensus is not None:
                said.append(f"{line.label} 전월비 예상치는 {consensus:.1f}%")
        narration = f"미국 {up.month.month}월 {topic(ind.name)} 한국 시간 {_kst(up.release)}에 발표됩니다."
        if said:
            narration += " " + ", ".join(said) + "입니다."
        return {"title": f"미국 {ind.name} 발표 예정", "subtitle": f"{up.month.month}월분 · {_kst(up.release)} KST",
                "lines": lines, "narration": narration}
    if ind.phase != "released":
        return None
    lines, said = [], []
    for line in ind.lines:
        vs = _vs(line.mom, line.consensus_mom)
        consensus = f" · 예상 {_pct(line.consensus_mom)} {vs}" if line.consensus_mom is not None else ""
        lines.append(f"{line.label} 전월비 {_pct(line.mom)}{consensus}")
        lines.append(f"{line.label} 전년비 {_pct(line.yoy)}")
        if line.mom is not None:
            said.append(f"{line.label} 전월비 {line.mom:.1f}%" + (f", 예상치 {vs}" if vs else ""))
    narration = f"미국 {ind.month.month}월 {topic(ind.name)} " + ", ".join(said) + "입니다." if said else ""
    return {"title": f"미국 {ind.name} 발표", "subtitle": f"{ind.month.month}월분",
            "lines": lines, "narration": narration}


def claims_event(ind) -> Optional[dict]:
    if ind.phase == "preview":
        consensus = f"{ind.next_consensus:,.0f}건" if ind.next_consensus is not None else "-"
        return {
            "title": "미국 실업수당 청구 발표 예정",
            "subtitle": f"{_kst(ind.next_release)} KST" if ind.next_release else "",
            "lines": [f"신규 청구 예상 {consensus}", f"직전 {ind.value:,.0f}건"],
            "narration": f"오늘 미국 신규 실업수당 청구 건수가 발표됩니다. 예상치는 {consensus}입니다."
            if ind.next_consensus is not None else "오늘 미국 신규 실업수당 청구 건수가 발표됩니다.",
        }
    if ind.phase != "released":
        return None
    vs = _vs(ind.value, ind.consensus, -3)
    lines = [f"신규 {ind.value:,.0f}건 ({ind.change:+,.0f}건)"]
    if ind.consensus is not None:
        lines.append(f"예상 {ind.consensus:,.0f}건 · {vs}")
    if ind.continuing is not None:
        lines.append(f"연속 {ind.continuing:,.0f}건")
    narration = f"미국 신규 실업수당 청구는 {ind.value:,.0f}건"
    narration += f", 예상치 {ind.consensus:,.0f}건 {vs}입니다." if ind.consensus is not None else "입니다."
    return {"title": "미국 실업수당 청구", "subtitle": f"{ind.week_end:%m/%d} 마감 주", "lines": lines,
            "narration": narration}


def _michigan_value(value, unit: str) -> str:
    if value is None:
        return "-"
    return f"{value:.1f}%" if unit == "%" else f"{value:.1f}"


def michigan_event(ind) -> Optional[dict]:
    if ind.phase == "preview" and ind.next_release:
        lines = [
            f"{line.label} 예상 {_michigan_value(ind.next_consensus.get(line.key), line.unit)}"
            for line in ind.lines if ind.next_consensus.get(line.key) is not None
        ] or [f"{line.label} 직전 {_michigan_value(line.value, line.unit)}" for line in ind.lines]
        return {
            "title": "미시간대 소비자조사 발표 예정",
            "subtitle": f"{ind.next_month.month}월 {MICHIGAN_KINDS.get(ind.next_kind, '')} · {_kst(ind.next_release)} KST",
            "lines": lines,
            "narration": "미국 미시간대 소비자조사가 발표될 예정입니다.",
        }
    if ind.phase != "released":
        return None
    lines = []
    for line in ind.lines:
        text = f"{line.label} {_michigan_value(line.value, line.unit)}"
        if line.consensus is not None:
            text += f" · 예상 {_michigan_value(line.consensus, line.unit)} {_vs(line.value, line.consensus)}"
        lines.append(text)
    head = ind.lines[0] if ind.lines else None
    narration = f"미국 {ind.month.month}월 미시간대 소비자조사"
    if head is not None and head.value is not None:
        narration += f", {topic(head.label)} {_michigan_value(head.value, head.unit)}입니다."
    else:
        narration += " 결과가 나왔습니다."
    return {"title": "미시간대 소비자조사", "subtitle": f"{ind.month.month}월 {MICHIGAN_KINDS.get(ind.kind, '')}",
            "lines": lines, "narration": narration}


def _events(macro) -> List[dict]:
    if macro is None:
        return []
    events = [inflation_event(ind) for ind in macro.inflation]
    if macro.claims is not None:
        events.append(claims_event(macro.claims))
    if macro.michigan is not None:
        events.append(michigan_event(macro.michigan))
    return [e for e in events if e and e.get("lines")]


def build_snapshot(kr_stocks, us_stocks, indices, macro, report_url: str,
                   now: Optional[dt.datetime] = None) -> dict:
    now = now or dt.datetime.now(dt.timezone.utc)
    return {
        "generated_at": now.astimezone(KST).isoformat(),
        "report_url": report_url,
        "indices": [_item(i) for i in indices],
        "us_stocks": [_item(i) for i in us_stocks],
        "kr_stocks": [_item(i) for i in kr_stocks],
        "rates": [_rate(r) for r in (macro.rates if macro else [])],
        "events": _events(macro),
    }


def save_snapshot(path, *args, **kwargs) -> None:
    Path(path).write_text(
        json.dumps(build_snapshot(*args, **kwargs), ensure_ascii=False, indent=1), encoding="utf-8"
    )


def load_snapshot(path) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))
