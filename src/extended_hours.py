"""정규장 마감 후 시세 - 미국 지수는 지수 선물, 미국 종목은 시간외(프리·애프터마켓) 거래.

- 지수(^GSPC, ^IXIC)는 정규장에서만 계산돼 장 마감 후 값이 없다. 거의 24시간 거래되는
  지수 선물(config.INDEX_FUTURES: ES=F, NQ=F)로 마감 이후 흐름을 보여준다. 선물은 지수와
  가격 수준이 달라(2026-11-25 ES 7,196.75 vs S&P500 7,182.78) 수준이 아니라 "정규장 마감
  시점 선물 가격 대비 지금 선물 가격" 등락률만 쓴다. 마감 시점은 지수 5분봉의 마지막 봉
  시각이라 조기 폐장일(13:00 마감)도 맞게 잡힌다. 나스닥 종합지수 선물은 없어 나스닥100
  선물(NQ)을 쓴다.
- 종목은 yfinance 5분봉 prepost=True의 마지막 값을 정규장 종가와 비교한다. 정규장 마지막 봉은
  prepost=False 5분봉으로 구한다(조기 폐장일에 시각으로 거르면 13:00 이후가 정규장으로 잡힌다).
  2026-12-06 21:00(미 동부)부터 나스닥·NYSE Arca 등이 23/5 거래(오버나이트 21:00~04:00,
  프리 04:00~09:30, 정규 09:30~16:00, 애프터 16:00~20:00, 매일 20:00~21:00 휴장, 일 21:00~금
  20:00)로 바뀌어, 한국 17:00 리포트(미 동부 03:00, 서머타임 04:00)에 오버나이트 시세가 생긴다.
  NYSE 본 거래소는 기존 시간 그대로지만 NYSE 상장 종목도 Arca 등에서 야간에 거래된다.
  yfinance가 오버나이트 봉을 주는지는 시작 전이라 확인하지 못했다(못 주면 가장 최근 애프터 값이
  나온다). 마지막 봉 시각으로 세션(프리/애프터/오버나이트)을 라벨에 표시한다(session_label).
- 지금이 정규장이면(시간외·선물 봉이 정규장 마지막 봉보다 늦지 않으면) None.
"""
from __future__ import annotations

import datetime as dt
from typing import Optional
from zoneinfo import ZoneInfo

import pandas as pd

from config import INDEX_FUTURES
from src.models import ExtendedQuote
from src.yf_data import price_history

INTRADAY = {"period": "5d", "interval": "5m"}
ET = ZoneInfo("America/New_York")


def session_label(as_of: dt.datetime) -> str:
    """시간외 봉 시각(미 동부)의 세션: 04:00~09:30 프리, 09:30~20:00 애프터(정규장 봉은 여기
    오지 않고, 조기 폐장일 13:00 이후도 애프터), 20:00~04:00 오버나이트."""
    t = as_of.astimezone(ET).time()
    if dt.time(4) <= t < dt.time(9, 30):
        return "프리"
    if dt.time(9, 30) <= t < dt.time(20):
        return "애프터"
    return "오버나이트"


def _closes(ticker: str, **kwargs) -> pd.Series:
    return price_history(ticker, **INTRADAY, **kwargs)["Close"]


def index_futures_quote(index_symbol: str) -> Optional[ExtendedQuote]:
    futures, label = INDEX_FUTURES[index_symbol]
    index_bars, futures_bars = _closes(index_symbol), _closes(futures)
    if index_bars.empty or futures_bars.empty:
        return None
    cash_close = index_bars.index[-1]
    at_close = futures_bars[futures_bars.index <= cash_close]
    if at_close.empty or futures_bars.index[-1] <= cash_close:
        return None
    reference, last = float(at_close.iloc[-1]), float(futures_bars.iloc[-1])
    return ExtendedQuote(
        label=label,
        change_pct=(last / reference - 1) * 100,
        as_of=futures_bars.index[-1].to_pydatetime(),
    )


def stock_extended_quote(ticker: str, regular_close: float) -> Optional[ExtendedQuote]:
    regular, with_ext = _closes(ticker), _closes(ticker, prepost=True)
    if regular.empty or with_ext.empty or with_ext.index[-1] <= regular.index[-1]:
        return None
    price = float(with_ext.iloc[-1])
    as_of = with_ext.index[-1].to_pydatetime()
    return ExtendedQuote(
        label=f"시간외({session_label(as_of)})",
        change_pct=(price / regular_close - 1) * 100,
        as_of=as_of,
        price=price,
    )
