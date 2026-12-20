import datetime as dt
import json

import pandas as pd
import pytest

from src.macro_indicators import (
    ClaimsIndicator,
    InflationIndicator,
    InflationLine,
    MacroIndicators,
    RateIndicator,
)
from src.models import ExtendedQuote, MarketItem
from youtube import upload
from youtube.make_short import SAMPLE_SNAPSHOT
from youtube.render import HEIGHT, WIDTH, render_scene
from youtube.script import build_scenes, slot_name, topic, video_description, video_title
from youtube.snapshot import build_snapshot, claims_event, inflation_event
from youtube.tts import speakable

KST = dt.timezone(dt.timedelta(hours=9))


def _item(name, symbol, market, price, change, unit, extended=None):
    close = pd.Series([price / (1 + change / 100), price])
    item = MarketItem.from_close(name, symbol, market, close, None, unit)
    item.extended = extended
    return item


@pytest.fixture
def snapshot():
    now = dt.datetime(2026, 12, 21, 8, 5, tzinfo=KST)
    indices = [
        _item("S&P500", "^GSPC", "INDEX", 6850.0, 0.5, "pt",
              ExtendedQuote("S&P500 선물", 0.2, now)),
        _item("나스닥", "^IXIC", "INDEX", 23000.0, -0.3, "pt"),
        _item("코스피", "^KS11", "INDEX", 4100.0, 1.2, "pt"),
        _item("코스닥", "^KQ11", "INDEX", 910.0, -0.5, "pt"),
    ]
    us = [_item("엔비디아", "NVDA", "US", 180.0, 3.0, "$"), _item("테슬라", "TSLA", "US", 400.0, -2.0, "$"),
          _item("애플", "AAPL", "US", 240.0, 0.0, "$")]
    kr = [_item("삼성전자", "005930", "KR", 98000.0, 1.5, "원")]
    macro = MacroIndicators(
        inflation=[],
        rates=[RateIndicator("미국채 10년", "10 Yr", 4.12, 4.09, now, "%"),
               RateIndicator("금", "GC=F", 4300.0, 4280.0, now, "$")],
    )
    return json.loads(json.dumps(build_snapshot(kr, us, indices, macro, "https://example.com/r/", now=now)))


def test_topic_particle():
    assert topic("코스피") == "코스피는"
    assert topic("나스닥") == "나스닥은"
    assert topic("금") == "금은"
    assert topic("S&P500") == "S&P500은"
    assert topic("CPI") == "CPI는"


def test_scenes_cover_all_sections(snapshot):
    scenes = build_scenes(snapshot)
    assert [s.key for s in scenes] == ["intro", "us_index", "kr_index", "rates", "us_stocks", "kr_stocks", "outro"]
    us_index = scenes[1]
    assert "S&P500은 0.50% 상승한 6,850.00" in us_index.narration
    assert "S&P500 선물은 0.20% 상승" in us_index.narration
    us_stocks = scenes[4]
    # 전 종목을 표에 싣고(등락률순), 보합 종목은 상승·하락 내레이션에서 뺀다
    assert [r.label for r in us_stocks.rows] == ["엔비디아", "애플", "테슬라"]
    assert us_stocks.narration == "미국 주요종목은 엔비디아 3.0% 상승, 테슬라 2.0% 하락입니다."
    assert "미국채 10년 금리는 4.12%로 3bp 상승" in scenes[3].narration


def test_title_and_description(snapshot):
    title = video_title(snapshot)
    assert title == "12/21(월) 아침 증시 브리핑 | 코스피 +1.2% 나스닥 -0.3% #Shorts"
    description = video_description(snapshot, build_scenes(snapshot))
    assert "상세 리포트: https://example.com/r/" in description
    assert "투자 권유가 아니며" in description


def test_slot_name():
    assert slot_name(dt.datetime(2026, 12, 21, 8, 0)) == "아침"
    assert slot_name(dt.datetime(2026, 12, 21, 17, 0)) == "오후"
    assert slot_name(dt.datetime(2026, 12, 21, 21, 30)) == "저녁"


def test_speakable():
    assert speakable("S&P500 +0.3%, 10년 -2bp, 금 $4,300.50, 12/21") == \
        "에스앤피 500 플러스 0.3퍼센트, 10년 마이너스 2베이시스포인트, 금 4,300.50달러, 12월 21일"
    assert speakable("4.12%로 3bp 상승") == "4.12퍼센트로 3베이시스포인트 상승"


def test_inflation_event_released():
    ind = InflationIndicator(
        name="CPI", month=dt.date(2026, 11, 1), prev_month=dt.date(2026, 10, 1), phase="released",
        lines=[InflationLine("헤드라인", 0.3, 2.9, consensus_mom=0.2),
               InflationLine("근원", 0.2, 3.0, consensus_mom=0.2)],
    )
    event = inflation_event(ind)
    assert event["lines"][0] == "헤드라인 전월비 +0.3% · 예상 +0.2% 상회"
    assert event["narration"] == "미국 11월 CPI는 헤드라인 전월비 0.3%, 예상치 상회, 근원 전월비 0.2%, 예상치 부합입니다."


def test_claims_event_released():
    ind = ClaimsIndicator(week_end=dt.date(2026, 12, 12), value=215000, prev=220000,
                          consensus=225000, phase="released")
    event = claims_event(ind)
    assert event["narration"] == "미국 신규 실업수당 청구는 215,000건, 예상치 225,000건 하회입니다."


def test_render_every_sample_scene():
    sample = json.loads(SAMPLE_SNAPSHOT.read_text(encoding="utf-8"))
    scenes = build_scenes(sample)
    for n, scene in enumerate(scenes):
        assert render_scene(scene, "헤더", n, len(scenes)).size == (WIDTH, HEIGHT)


class _Response:
    def __init__(self, status, payload=None, headers=None):
        self.status_code, self._payload, self.headers, self.text = status, payload or {}, headers or {}, ""

    def json(self):
        return self._payload


def test_upload_flow(monkeypatch, tmp_path):
    video = tmp_path / "v.mp4"
    video.write_bytes(b"0" * 10)
    calls = []

    def fake_post(url, **kwargs):
        calls.append(("POST", url))
        if url == upload.TOKEN_URL:
            assert kwargs["data"]["grant_type"] == "refresh_token"
            return _Response(200, {"access_token": "at"})
        meta = json.loads(kwargs["data"].decode("utf-8"))
        assert meta["status"]["privacyStatus"] == "private"
        assert kwargs["headers"]["X-Upload-Content-Length"] == "10"
        return _Response(200, headers={"Location": "https://upload/session"})

    def fake_put(url, **kwargs):
        calls.append(("PUT", url))
        return _Response(201, {"id": "abc123"})

    monkeypatch.setattr(upload.requests, "post", fake_post)
    monkeypatch.setattr(upload.requests, "put", fake_put)
    monkeypatch.delenv("YOUTUBE_PRIVACY", raising=False)
    assert upload.upload_video(video, "t", "d", [], ("id", "secret", "rt")) == "abc123"
    assert [c[0] for c in calls] == ["POST", "POST", "PUT"]


def test_privacy_validation(monkeypatch):
    monkeypatch.setenv("YOUTUBE_PRIVACY", "Public")
    assert upload.privacy_status() == "public"
    monkeypatch.setenv("YOUTUBE_PRIVACY", "everyone")
    with pytest.raises(upload.YouTubeUploadError):
        upload.privacy_status()
