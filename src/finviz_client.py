"""Finviz 스냅샷 페이지에서 Forward P/E, Forward EPS(EPS next Y), 애널리스트 평점을 스크래핑."""
from __future__ import annotations

import json
import logging
import re
from typing import Optional

import requests

logger = logging.getLogger(__name__)

_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/122.0 Safari/537.36"
    )
}

# Finviz 종목 스냅샷 페이지는 각 항목이 아래 형태의 고정 마크업으로 렌더링된다:
# <div class="snapshot-td-label">{label}</div></td><td ...><div class="snapshot-td-content"><b>{value}</b>
# 값이 양/음 등으로 색칠되는 항목은 <b><span class="color-text ...">{value}</span></b>처럼
# 한 번 더 감싸져 있어(예: 고PER 종목의 Forward P/E), <b> 안의 태그를 벗겨내고 읽는다.
_FIELD_PATTERN = (
    r'snapshot-td-label">{label}</div></td>'
    r'<td[^>]*><div class="snapshot-td-content"><b>(.*?)</b>'
)
_TAG_RE = re.compile(r"<[^>]+>")


def _parse_field(html: str, label: str) -> Optional[float]:
    match = re.search(_FIELD_PATTERN.format(label=re.escape(label)), html)
    if not match:
        return None
    raw = _TAG_RE.sub("", match.group(1)).strip().rstrip("%")
    if raw in ("-", ""):
        return None
    try:
        return float(raw.replace(",", ""))
    except ValueError:
        return None


def fetch_forward_metrics(ticker: str) -> dict:
    """{'forward_pe': float|None, 'forward_eps': float|None}.

    Finviz는 국내(KRX) 종목을 다루지 않고, 미국 종목도 페이지 구조 변경이나
    차단으로 실패할 수 있어 예외 상황에서는 항상 None을 채워 반환한다.
    """
    url = f"https://finviz.com/quote.ashx?t={ticker}"
    try:
        resp = requests.get(url, headers=_HEADERS, timeout=10)
        resp.raise_for_status()
    except requests.RequestException as e:
        logger.warning("Finviz 조회 실패 %s: %s", ticker, e)
        return {"forward_pe": None, "forward_eps": None}

    html = resp.text
    return {
        "forward_pe": _parse_field(html, "Forward P/E"),
        "forward_eps": _parse_field(html, "EPS next Y"),
    }


# 스냅샷 페이지의 애널리스트 평점 표는 같은 데이터를 JSON으로도 심어 둔다:
# <script type="application/json" data-ssr-props="ssr-island-analyst-ratings-0">{"ratings":[...]}
# 표 마크업(HTML)보다 이 JSON이 구조가 단순해 이것을 읽는다 (2026-11-20 확인).
_RATINGS_JSON_RE = re.compile(
    r'<script type="application/json" data-ssr-props="ssr-island-analyst-ratings-\d+">(.*?)</script>',
    re.S,
)


def parse_analyst_ratings(html: str) -> list[dict]:
    """[{'date': 'YYYY-MM-DD', 'firm': str, 'price_target': float|None}, ...] (최신순)."""
    match = _RATINGS_JSON_RE.search(html)
    if not match:
        return []
    try:
        ratings = json.loads(match.group(1)).get("ratings") or []
    except ValueError:
        return []
    rows = []
    for r in ratings:
        raw = str(r.get("priceTarget") or "")
        # "$135" 또는 하향/상향 시 "$150 → $135" 형태 -> 마지막 값이 현재 목표주가
        prices = re.findall(r"\d[\d,]*(?:\.\d+)?", raw)
        target = float(prices[-1].replace(",", "")) if prices else None
        rows.append({"date": r.get("date") or "", "firm": (r.get("firm") or "").strip(), "price_target": target})
    return rows


def fetch_analyst_ratings(ticker: str) -> list[dict]:
    """Finviz 기관별 평점·목표주가. 실패 시 빈 리스트."""
    url = f"https://finviz.com/quote.ashx?t={ticker}"
    try:
        resp = requests.get(url, headers=_HEADERS, timeout=10)
        resp.raise_for_status()
    except requests.RequestException as e:
        logger.warning("Finviz 애널리스트 평점 조회 실패 %s: %s", ticker, e)
        return []
    return parse_analyst_ratings(resp.text)
