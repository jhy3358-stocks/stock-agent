"""기관(증권사)별 목표주가를 여러 소스에서 모아 기관 기준으로 중복을 없애고 평균을 낸다.

소스 (2026-11-20 요청: Yahoo·Seeking Alpha·Finviz에서 확인되는 모든 기관, 중복 제거):
- Yahoo: yfinance upgrades_downgrades (기관별 currentPriceTarget). .info의 targetMeanPrice는
  기관명이 없는 집계값이라 중복 제거가 불가능해, 기관별 목록을 하나도 못 구했을 때만 쓴다.
- Finviz: 스냅샷 페이지 애널리스트 평점 표 (src/finviz_client.py).
- Seeking Alpha: 공개 API가 없고 기관별 목표주가가 유료 화면에 있어 자동 수집하지 않는다.
  확인한 기관은 config.ANALYST_TARGETS_MANUAL에 직접 적는다 (그 외 소스에서 본 기관도 가능).

같은 기관이 여러 소스·여러 날짜에 나오면 가장 최근 날짜의 목표주가 하나만 남긴다
(같은 날짜면 직접 입력 > Finviz > Yahoo 순). 목표주가 없이 등급만 낸 기관은 빠진다.
"""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Optional

from config import ANALYST_TARGETS_MANUAL
from src.concurrency import safe_call
from src.finviz_client import fetch_analyst_ratings
from src.yf_data import yahoo_info

logger = logging.getLogger(__name__)

# 이보다 오래된 목표주가는 평균에서 뺀다 (기관 목표주가는 보통 12개월 목표)
MAX_AGE_DAYS = 365

# 같은 날짜일 때 우선순위 (높을수록 우선)
_SOURCE_PRIORITY = {"직접입력": 2, "Finviz": 1, "Yahoo": 0}

# 소스마다 기관명이 조금씩 달라(예: Yahoo "Seaport Global" / Finviz "Seaport Research Partners")
# 흔한 회사 형태·업종 단어를 떼고 비교한다. 그래도 다른 이름은 _ALIASES로 묶는다.
_GENERIC_WORDS = {
    "research", "securities", "partners", "global", "capital", "markets", "market", "group",
    "co", "company", "inc", "llc", "ltd", "lp", "financial", "advisors", "investment",
    "investments", "the", "and", "of",
}
_ALIASES = {
    "bofa": "bankofamerica",
    "bankamerica": "bankofamerica",
    "bofamerrilllynch": "bankofamerica",
    "jpmorganchase": "jpmorgan",
    "citizensjmp": "citizens",
    "jmp": "citizens",
    "citi": "citigroup",
    "citigroup": "citigroup",
    "goldman": "goldmansachs",
    "rbc": "rbccapital",
    "rbccapital": "rbccapital",
    "keybanc": "keybanc",
    "evercoreisi": "evercore",
}


def firm_key(firm: str) -> str:
    """기관명 비교용 키: 소문자, 구두점·일반 단어 제거, 별칭 통일."""
    words = re.findall(r"[a-z0-9]+", firm.lower().replace("&", " and ").replace(".", ""))
    core = [w for w in words if w not in _GENERIC_WORDS] or words
    key = "".join(core)
    return _ALIASES.get(key, key)


@dataclass
class FirmTarget:
    firm: str
    price_target: float
    date: str  # YYYY-MM-DD
    source: str


@dataclass
class AnalystConsensus:
    mean: float
    count: int  # 중복 제거 후 기관 수
    targets: list[FirmTarget]
    deduplicated: bool  # False면 기관별 목록 없이 Yahoo 집계값(targetMeanPrice)을 쓴 것


def _yahoo_targets(ticker: str) -> list[FirmTarget]:
    import yfinance as yf

    df = yf.Ticker(ticker).upgrades_downgrades
    if df is None or df.empty or "currentPriceTarget" not in df.columns:
        return []
    out = []
    for when, row in df.iterrows():
        target = row.get("currentPriceTarget")
        if target and target > 0:
            out.append(FirmTarget(str(row["Firm"]).strip(), float(target), str(when)[:10], "Yahoo"))
    return out


def _finviz_targets(ticker: str) -> list[FirmTarget]:
    return [
        FirmTarget(r["firm"], r["price_target"], r["date"], "Finviz")
        for r in fetch_analyst_ratings(ticker)
        if r["firm"] and r["price_target"]
    ]


def _manual_targets(ticker: str) -> list[FirmTarget]:
    return [
        FirmTarget(e["firm"], float(e["price_target"]), e["date"], "직접입력")
        for e in ANALYST_TARGETS_MANUAL.get(ticker, [])
    ]


def deduplicate(targets: list[FirmTarget], today: Optional[date] = None) -> list[FirmTarget]:
    """기관별로 가장 최근 목표주가 하나만 남긴다 (MAX_AGE_DAYS 지난 것은 제외)."""
    cutoff = ((today or date.today()) - timedelta(days=MAX_AGE_DAYS)).isoformat()
    latest: dict[str, FirmTarget] = {}
    for t in targets:
        if t.date < cutoff:
            continue
        key = firm_key(t.firm)
        cur = latest.get(key)
        rank = (t.date, _SOURCE_PRIORITY.get(t.source, 0))
        if cur is None or rank > (cur.date, _SOURCE_PRIORITY.get(cur.source, 0)):
            latest[key] = t
    return sorted(latest.values(), key=lambda t: t.date, reverse=True)


def analyst_consensus(ticker: str) -> Optional[AnalystConsensus]:
    """Yahoo·Finviz·직접입력 기관 목표주가의 중복 제거 평균. 아무것도 없으면 None."""
    collected = (
        safe_call(f"{ticker} Yahoo 기관 목표주가 조회", _yahoo_targets, ticker, default=[])
        + safe_call(f"{ticker} Finviz 기관 목표주가 조회", _finviz_targets, ticker, default=[])
        + _manual_targets(ticker)
    )
    targets = deduplicate(collected)
    if targets:
        mean = sum(t.price_target for t in targets) / len(targets)
        return AnalystConsensus(mean, len(targets), targets, deduplicated=True)

    info = yahoo_info(ticker)
    mean, count = info.get("targetMeanPrice"), info.get("numberOfAnalystOpinions")
    if not mean:
        return None
    return AnalystConsensus(float(mean), int(count or 0), [], deduplicated=False)
