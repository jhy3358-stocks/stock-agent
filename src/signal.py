"""적정주가(GRAV 모델 + M-GRAV·M-GRAV(FCI) 모델 + 성장주 Growth FV, 최후 폴백으로 RSI50 평균가)
표시와 RSI 결합 매수/매도 참고 신호."""
from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Optional

from config import LISTING_PRICES, RSI_PERIOD, VALUATION
from src.analyst_targets import analyst_consensus
from src.concurrency import safe_call
from src.formatting import format_price
from src.growth_data import RSI50_120M_SYMBOLS, growth_fair_value, item_rsi50, required_condition_text
from src.indicators import gap_pct, rsi
from src.models import MarketItem
from src.rsi50 import rsi50_fair_value
from src.valuation import (
    fair_value_inputs,
    grav_readiness,
    is_sane,
    m_grav_fair_value,
    m_grav_fci_fair_value,
    target_price,
)

logger = logging.getLogger(__name__)

# 매수/매도 관점 판단 기준 (GRAV·M-GRAV·Growth FV 공통)
#   매수 관점 우세: RSI(14) < RSI_OVERSOLD  이고 적정주가 대비 괴리율 <= -FAIR_VALUE_GAP_THRESHOLD
#   매도 관점 우세: RSI(14) > RSI_OVERBOUGHT 이고 적정주가 대비 괴리율 >= +FAIR_VALUE_GAP_THRESHOLD
FAIR_VALUE_GAP_THRESHOLD = 10.0
RSI_OVERSOLD = 30.0
RSI_OVERBOUGHT = 70.0

# 적정주가 표시·매매 신호에 쓰는 Growth FV 단계. 3단계(매출 미미, TAM·성공확률
# 가정에 거의 전적으로 의존)는 가정 민감도가 너무 커서 RSI50 평균가로 대신한다.
GROWTH_FV_STAGES = (1, 2)

# GRAV·M-GRAV를 구해도 RSI50 평균가를 함께 표시하는 종목. SPCX는 2026-10 흑자 전환으로
# GRAV·M-GRAV에 막 넘어와 이력이 짧으니, 이전에 쓰던 추세 기준 값도 나란히 보여준다.
# TSLA는 주가가 미래 사업 기대로 움직여 이익 기반 모델과 차이가 커서 추세 기준 값을 함께 본다.
RSI50_ALONGSIDE_SYMBOLS = {"SPCX", "TSLA"}


@dataclass
class _Valuation:
    label: str  # 매매 신호에 표시하는 모델명
    value: float
    gap: float  # (현재가-적정주가)/적정주가 * 100
    display_label: str  # 적정주가 줄에 표시하는 라벨
    suffix: str = ""  # 적정주가 줄 뒤에 덧붙이는 설명 (Growth FV 역산 필요조건)


def _valuations(item: MarketItem) -> list[_Valuation]:
    """기업가치 기반 적정주가 목록 (적정주가 줄과 매매 신호가 공유하는 우선순위).

    GRAV·M-GRAV 중 구할 수 있는 값을 모두 쓰고, 둘 다 없을 때만 Growth FV
    (1·2단계)를 쓴다. spec §10에 따라 Growth FV는 "가정 기반 추정"임을 표시하고
    역산 필요조건을 함께 보여준다. 여기까지가 기업가치 모델이고, 하나도 없으면
    _fair_values()가 RSI50 평균가로 넘어간다.

    한 종목의 계산 실패가 리포트 전체를 멈추지 않도록 예외는 격리하고(빈 목록),
    현재가 대비 10배 이상 벗어난 값은 데이터 오염·가정 오류로 보고 버린다.
    """
    return safe_call(f"{item.symbol} 적정주가 계산", _compute_valuations, item, default=[])


# 적정주가 줄·매매 신호를 텍스트/HTML 리포트에서 각각 계산해 같은 종목이 여러 번
# 검사되므로, 범위 이탈 경고는 (종목, 모델)당 한 번만 남긴다.
_warned_out_of_band: set[tuple[str, str]] = set()


def _sane(item: MarketItem, label: str, value: float) -> bool:
    if is_sane(value, item.current_price):
        return True
    if (item.symbol, label) in _warned_out_of_band:
        return False
    _warned_out_of_band.add((item.symbol, label))
    logger.warning(
        "%s %s 적정주가 %.2f가 현재가 %.2f 대비 범위를 벗어나 제외",
        item.symbol, label, value, item.current_price,
    )
    return False


def _compute_valuations(item: MarketItem) -> list[_Valuation]:
    inputs = fair_value_inputs(item)
    result = []
    for label, value in (
        ("GRAV", target_price(**inputs) if inputs else None),
        ("M-GRAV", m_grav_fair_value(item)),
        ("M-GRAV(FCI)", m_grav_fci_fair_value(item)),
    ):
        if value and _sane(item, label, value):
            result.append(_Valuation(label, value, gap_pct(item.current_price, value), label))
    if result:
        return result
    if item.symbol in RSI50_120M_SYMBOLS:
        return []  # Growth FV를 건너뛰고 120분봉 RSI50 평균가로 넘어간다

    growth = growth_fair_value(item)
    if growth is not None and growth.stage in GROWTH_FV_STAGES and _sane(item, "Growth FV", growth.fv):
        return [
            _Valuation(
                "Growth FV",
                growth.fv,
                growth.gap_pct,
                "Growth FV, 가정 기반 추정",
                f" · {required_condition_text(growth)}",
            )
        ]
    return []


def _rsi50_valuation(item: MarketItem) -> Optional[_Valuation]:
    """RSI50 평균가 적정주가 - GRAV/M-GRAV/Growth FV(1·2단계) 모두 못 구할 때 쓴다.

    최근 126거래일 동안 RSI(14)가 50을 지나간 가격들의 평균(교차점이 없으면 역산
    P50 평균, SPCX·ANT는 120분봉 RSI 기준)으로, 기업가치가 아니라 추세의 중심 가격이라 라벨에 "추세 기준"을
    밝혀 다른 모델과 구분한다.
    """
    result = item_rsi50(item)
    fair = rsi50_fair_value(result)
    if fair is None:
        return None
    value, method = fair
    notes = [method]
    if result.timeframe == "120m":
        notes.insert(0, "120분봉")
    if result.data_insufficient:
        notes.append("이력 짧음")
    return _Valuation(
        "RSI50 평균가",
        value,
        gap_pct(item.current_price, value),
        f"RSI50 평균가, 추세 기준·{'/'.join(notes)}",
    )


def _fair_values(item: MarketItem) -> list[_Valuation]:
    """적정주가 줄과 매매 신호가 함께 쓰는 최종 적정주가 목록.

    GRAV·M-GRAV → Growth FV(1·2단계) → RSI50 평균가 순으로, 앞 단계가 하나도
    없을 때만 다음 단계로 넘어간다. 단 RSI50_ALONGSIDE_SYMBOLS 종목은 RSI50 평균가를
    항상 뒤에 덧붙인다. 신규상장 종목(config.LISTING_PRICES)은 상장가만 쓴다. 단
    신규상장이어도 RSI50_120M_SYMBOLS 종목(ANT, 2026-12-06 요청)은 120분봉 RSI50 평균가를
    쓰고, 분봉이 부족해 못 구할 때만 상장가로 대신한다.
    """
    listing = LISTING_PRICES.get(item.symbol)
    if listing is not None:
        if item.symbol in RSI50_120M_SYMBOLS:
            rsi50 = safe_call(f"{item.symbol} RSI50 평균가 계산", _rsi50_valuation, item, default=None)
            if rsi50 is not None:
                return [rsi50]
        return [_Valuation("상장가", listing, gap_pct(item.current_price, listing), "상장가")]
    valuations = _valuations(item)
    if valuations and item.symbol not in RSI50_ALONGSIDE_SYMBOLS:
        return valuations
    rsi50 = safe_call(f"{item.symbol} RSI50 평균가 계산", _rsi50_valuation, item, default=None)
    return valuations + [rsi50] if rsi50 is not None else valuations


def _analyst_target_text(item: MarketItem) -> Optional[str]:
    """신규상장 종목에 붙이는 "목표주가(기관 N곳 평균) .. (괴리율 ..%)". 조회 실패 시 None.

    Yahoo·Finviz·직접입력(config.ANALYST_TARGETS_MANUAL) 기관 목표주가를 기관 기준으로
    중복 제거해 평균한다. 기관별 목록이 하나도 없을 때만 Yahoo 집계 평균을 쓴다.
    """
    consensus = analyst_consensus(item.symbol)
    if consensus is None:
        return None
    if consensus.deduplicated:
        label = f"기관 {consensus.count}곳 평균"
    else:
        label = f"Yahoo 컨센서스 {consensus.count}명" if consensus.count else "Yahoo 컨센서스"
    return (
        f"목표주가({label}) {format_price(consensus.mean, item.unit)} "
        f"(괴리율 {gap_pct(item.current_price, consensus.mean):+.1f}%)"
    )


def fair_value_line(item: MarketItem) -> str:
    """리포트에 표시할 적정주가 요약 한 줄: "적정주가(라벨) .. (괴리율 ..%)"를 나란히.

    신규상장 종목은 상장가 적정주가 뒤에 애널리스트 목표주가 평균을 덧붙인다.
    """
    parts = [
        f"적정주가({v.display_label}) {format_price(v.value, item.unit)} (괴리율 {v.gap:+.1f}%){v.suffix}"
        for v in _fair_values(item)
    ]
    if item.symbol in LISTING_PRICES:
        target = safe_call(f"{item.symbol} 목표주가 조회", _analyst_target_text, item, default=None)
        if target:
            parts.append(target)
    return ", ".join(parts) if parts else "적정주가 데이터 없음"


def grav_readiness_line(item: MarketItem) -> Optional[str]:
    """GRAV·M-GRAV를 아직 못 쓰는 종목(config.VALUATION 미등록)이
    전환 가능한 상태가 되면 리포트에 알림 한 줄을 띄운다. 아니면 None.

    g·beta·m_score는 사람이 조사해 config에 넣어야 실제로 GRAV·M-GRAV로 바뀐다.
    신규상장 종목(ANT 등)도 흑자 전환 시점을 알 수 있도록 똑같이 검사한다(2026-12-06~).
    """
    if item.market == "INDEX" or item.symbol in VALUATION:
        return None
    ready = safe_call(f"{item.symbol} GRAV 전환 가능 여부 확인", grav_readiness, item, default=None)
    if ready is None:
        return None
    return (
        f"※ GRAV·M-GRAV 전환 가능: EPS {format_price(ready.eps, item.unit)}, "
        f"Target P/E {ready.target_pe:.1f}, 추정 GRAV {format_price(ready.estimate, item.unit)} "
        f"(g 0% 가정·beta {ready.beta:.2f}) → config.py VALUATION(g·beta)·M_GRAV(m_score·m_score_fci) 입력 필요"
    )


def trading_signal(item: MarketItem) -> Optional[str]:
    """적정주가(GRAV·M-GRAV·Growth FV·RSI50 평균가) 대비 괴리율 + RSI(14)로
    매수/매도 관점을 판단한다.

    - 매수 관점 우세: RSI < 30 이고, 적정주가보다 10% 이상 싼 모델이 하나 이상
    - 매도 관점 우세: RSI > 70 이고, 적정주가보다 10% 이상 비싼 모델이 하나 이상
    - 모델마다 따로 판정해 조건을 충족한 모델과 그 괴리율을 함께 표시한다.
    - 그 외(중립/판단보류)나 적정주가가 없는 종목은 화면에 띄우지 않도록 None.
    """
    valuations = _fair_values(item)
    if not valuations:
        return None

    rsi_value = rsi(item.close, RSI_PERIOD)
    if rsi_value is None:
        return None

    if rsi_value < RSI_OVERSOLD:
        view = "매수 관점 우세"
        hits = [v for v in valuations if v.gap <= -FAIR_VALUE_GAP_THRESHOLD]
    elif rsi_value > RSI_OVERBOUGHT:
        view = "매도 관점 우세"
        hits = [v for v in valuations if v.gap >= FAIR_VALUE_GAP_THRESHOLD]
    else:
        return None

    if not hits:
        return None
    detail = ", ".join(f"{v.label} 괴리율 {v.gap:+.1f}%" for v in hits)
    return f"{view} (RSI {rsi_value:.1f} · {detail})"
