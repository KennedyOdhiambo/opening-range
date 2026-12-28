from __future__ import annotations

import pytest
from conftest import make_day, make_frame

from opening_range.data.sessions import audit_sessions, build_sessions, execution_bars
from opening_range.signals.regimes import THREE_BAND, assign_regime


def test_assign_regime_boundaries():
    assert assign_regime(100.0) == "R1"
    assert assign_regime(100.25) == "R2"
    assert assign_regime(150.0) == "R2"
    assert assign_regime(275.0) == "R6"
    assert assign_regime(300.0) == "R7"
    assert assign_regime(500.0) == "R8"
    assert assign_regime(500.25) == "R9"


def test_three_band_mapping():
    assert THREE_BAND["R2"] == "R1"
    assert THREE_BAND["R5"] == "R3"
    assert THREE_BAND["R9"] == "R8"


def test_build_sessions_points():
    df = make_frame(make_day("2024-01-02", width=80, mode="up"))
    sess = build_sessions(df, scale="points")
    assert len(sess) == 1
    assert sess[0].width == pytest.approx(80.0)
    assert sess[0].k == 1.0
    assert assign_regime(sess[0].width) == "R1"


def test_build_sessions_percent_scaling():
    df = make_frame(make_day("2024-01-02", width=80, base=11000.0, mode="up"))
    sess = build_sessions(df, scale="percent")
    assert sess[0].k == pytest.approx(2.0)
    assert sess[0].width == pytest.approx(160.0)


def test_incomplete_session_dropped():
    day = make_day("2024-01-02", width=80, mode="up")
    day = day.drop(day.index[10])  # missing morning bar breaks completeness
    df = make_frame(day)
    assert build_sessions(df, scale="points") == []
    assert audit_sessions(df, scale="points") == {"dates_seen": 1, "sessions_complete": 0}


def test_missing_opening_bar_dropped():
    day = make_day("2024-01-02", width=80, mode="up")
    day = day.drop(day.index[4])  # 09:50 bar
    assert build_sessions(make_frame(day), scale="points") == []


def test_execution_bars_match_paper_resolution():
    df = make_frame(make_day("2024-01-02", width=80, mode="up"))
    sess = build_sessions(df, scale="points")[0]
    eb = execution_bars(sess.bars)
    assert len(eb) == 36 + 12 + 1  # 5m to 12:55, 15m to 15:45, 1h 16:00-17:00
    assert eb.index[0].strftime("%H:%M") == "10:00"
    assert eb.index[35].strftime("%H:%M") == "12:55"
    assert eb.index[36].strftime("%H:%M") == "13:00"
    assert eb.index[-2].strftime("%H:%M") == "15:45"
    assert eb.index[-1].strftime("%H:%M") == "16:00"
    hour = sess.bars[(sess.bars.index.hour == 16)]
    assert eb.iloc[-1]["high"] == pytest.approx(hour["high"].max())
    assert eb.iloc[-1]["low"] == pytest.approx(hour["low"].min())
    assert eb.iloc[-1]["close"] == pytest.approx(hour.iloc[-1]["close"])


def test_opening_range_high_low():
    df = make_frame(make_day("2024-01-02", width=200, mode="up"))
    sess = build_sessions(df, scale="points")[0]
    assert sess.range_high - sess.range_low == pytest.approx(200.0)
    assert sess.date.isoformat() == "2024-01-02"
    assert sess.bars.index.tz is not None
