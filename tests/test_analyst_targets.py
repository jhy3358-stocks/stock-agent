"""기관 목표주가 수집·중복 제거 테스트 (src/analyst_targets.py, src/finviz_client.py)."""
from __future__ import annotations

from datetime import date

import src.analyst_targets as at
from src.analyst_targets import FirmTarget, deduplicate, firm_key
from src.finviz_client import parse_analyst_ratings

TODAY = date(2026, 11, 20)


def test_firm_key_merges_name_variants():
    assert firm_key("Seaport Global") == firm_key("Seaport Research Partners")
    assert firm_key("JP Morgan") == firm_key("J.P. Morgan") == firm_key("JPMorgan")
    assert firm_key("BofA Securities") == firm_key("Bank of America")
    assert firm_key("Citizens JMP") == firm_key("Citizens")
    assert firm_key("Wolfe Research") != firm_key("Needham")


def test_deduplicate_keeps_latest_per_firm_and_prefers_manual_on_same_day():
    targets = [
        FirmTarget("Needham", 150.0, "2026-11-19", "Yahoo"),
        FirmTarget("Needham", 150.0, "2026-11-19", "Finviz"),
        FirmTarget("JP Morgan", 200.0, "2026-10-01", "Yahoo"),
        FirmTarget("JPMorgan", 230.0, "2026-11-18", "Finviz"),
        FirmTarget("Goldman Sachs", 140.0, "2026-11-20", "Finviz"),
        FirmTarget("Goldman Sachs", 145.0, "2026-11-20", "직접입력"),
        FirmTarget("Old Firm", 50.0, "2025-01-01", "Yahoo"),
    ]
    by_key = {firm_key(t.firm): t for t in deduplicate(targets, today=TODAY)}
    assert len(by_key) == 3
    assert by_key["jpmorgan"].price_target == 230.0
    assert by_key["goldmansachs"].price_target == 145.0
    assert "oldfirm" not in by_key


def test_parse_finviz_ratings_json():
    html = (
        '<script type="application/json" data-ssr-props="ssr-island-analyst-ratings-0">'
        '{"ratings":[{"date":"2026-11-19","firm":"Wolfe Research","priceTarget":"$135"},'
        '{"date":"2026-11-16","firm":"CLSA","priceTarget":"$425 \\u2192 $255"},'
        '{"date":"2026-11-16","firm":"KGI Securities","priceTarget":""}]}</script>'
    )
    rows = parse_analyst_ratings(html)
    assert [r["price_target"] for r in rows] == [135.0, 255.0, None]


def test_consensus_merges_sources_and_manual(monkeypatch):
    monkeypatch.setattr(at, "_yahoo_targets", lambda t: [
        FirmTarget("Citizens", 125.0, "2026-11-19", "Yahoo"),
        FirmTarget("Needham", 150.0, "2026-11-19", "Yahoo"),
    ])
    monkeypatch.setattr(at, "_finviz_targets", lambda t: [
        FirmTarget("Needham", 150.0, "2026-11-19", "Finviz"),
        FirmTarget("Melius", 155.0, "2026-11-19", "Finviz"),
    ])
    monkeypatch.setattr(at, "ANALYST_TARGETS_MANUAL", {
        "ANT": [{"firm": "Goldman Sachs", "price_target": 130.0, "date": "2026-11-20", "source": "Seeking Alpha"}]
    })
    monkeypatch.setattr(at, "deduplicate", lambda targets: deduplicate(targets, today=TODAY))
    c = at.analyst_consensus("ANT")
    assert c.deduplicated and c.count == 4
    assert c.mean == (125 + 150 + 155 + 130) / 4


def test_consensus_falls_back_to_yahoo_aggregate(monkeypatch):
    monkeypatch.setattr(at, "_yahoo_targets", lambda t: [])
    monkeypatch.setattr(at, "_finviz_targets", lambda t: [])
    monkeypatch.setattr(at, "yahoo_info", lambda t: {"targetMeanPrice": 118.9, "numberOfAnalystOpinions": 6})
    c = at.analyst_consensus("ANT")
    assert not c.deduplicated and c.mean == 118.9 and c.count == 6
