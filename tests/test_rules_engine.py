from __future__ import annotations

import pandas as pd
import pytest
from conftest import make_day, make_frame

from opening_range.backtest.engine import EngineParams, run_backtest
from opening_range.data.sessions import build_sessions
from opening_range.signals.regimes import assign_regime
from opening_range.signals.rules import trade_specs

FEES = EngineParams(slippage_scenario="fees_only")


def _run(day: pd.DataFrame, scale: str = "points", params: EngineParams = FEES):
    sess = build_sessions(make_frame(day), scale=scale)
    assert len(sess) == 1
    return sess[0], run_backtest(sess, params=params)


def test_r1_follow_target():
    sess, res = _run(make_day("2024-01-02", width=80, mode="up"))
    assert assign_regime(sess.width) == "R1"
    assert len(res.trades_df) == 1
    t = res.trades_df.iloc[0]
    assert t["direction"] == "long"
    assert t["exit_reason"] == "target"
    assert t["net_usd"] == pytest.approx(250 * 20 - 15)


def test_r2_hour_fade():
    sess, res = _run(make_day("2024-01-02", width=120, mode="fade_r2"))
    assert assign_regime(sess.width) == "R2"
    assert len(res.trades_df) == 1
    t = res.trades_df.iloc[0]
    assert t["direction"] == "short"
    assert str(t["entry_ts"].time())[:5] == "11:00"


def test_r3_retest_limit_fill():
    sess, res = _run(make_day("2024-01-02", width=160, mode="retest_r3"))
    assert assign_regime(sess.width) == "R3"
    specs = trade_specs(sess, "R3")
    assert specs and specs[0]["entry_kind"] == "limit"
    assert len(res.trades_df) == 1
    assert res.trades_df.iloc[0]["direction"] == "long"


def test_r4_first_touch():
    sess, res = _run(make_day("2024-01-02", width=185, mode="up"))
    assert assign_regime(sess.width) == "R4"
    assert len(res.trades_df) == 1
    assert res.trades_df.iloc[0]["direction"] == "long"


def test_r5_follow_at_1100():
    sess, res = _run(make_day("2024-01-02", width=220, mode="up"))
    assert assign_regime(sess.width) == "R5"
    assert len(res.trades_df) == 1
    t = res.trades_df.iloc[0]
    assert str(t["entry_ts"].time())[:5] == "11:00"
    assert t["direction"] == "long"


def test_r7_hour_check_follow():
    sess, res = _run(make_day("2024-01-02", width=285, mode="up"))
    assert assign_regime(sess.width) == "R7"
    assert len(res.trades_df) == 1
    assert res.trades_df.iloc[0]["direction"] == "long"


def test_r8_fade_then_flip():
    sess, res = _run(make_day("2024-01-02", width=320, mode="up_then_down"))
    assert assign_regime(sess.width) == "R8"
    assert list(res.trades_df["leg"]) == ["fade", "follow"]
    assert list(res.trades_df["direction"]) == ["short", "long"]
    assert res.trades_df.iloc[0]["exit_reason"] == "flip"


def test_lock_stop_exits_once_at_locked_level():
    sess, res = _run(make_day("2024-01-02", width=120, mode="lock_r2"))
    assert assign_regime(sess.width) == "R2"
    t = res.trades_df.iloc[0]
    assert t["direction"] == "short"
    assert t["exit_reason"] == "lock"
    # short from base, locked stop = entry - lock_to (50) -> +50 pts = +$1000 - fees
    assert t["net_usd"] == pytest.approx(50 * 20 - 15)


def test_stand_aside_bands():
    for width, regime in [(260, "R6"), (600, "R9")]:
        sess, res = _run(make_day("2024-01-02", width=width, mode="up"))
        assert assign_regime(sess.width) == regime
        assert res.trades_df.empty


def test_cost_scenarios():
    day = make_day("2024-01-02", width=80, mode="up")
    _, fees_only = _run(day, params=EngineParams(slippage_scenario="fees_only"))
    _, flat = _run(day, params=EngineParams(slippage_scenario="flat50"))
    _, scaled = _run(day, params=EngineParams(slippage_scenario="price_scaled"))
    f = float(fees_only.trades_df.iloc[0]["net_usd"])
    assert float(flat.trades_df.iloc[0]["net_usd"]) == pytest.approx(f - 50)
    # open = 22000 reference -> scaled slippage = $50
    assert float(scaled.trades_df.iloc[0]["net_usd"]) == pytest.approx(f - 50)


def test_percent_scale_changes_regime():
    day = make_day("2024-01-02", width=80, base=11000.0, mode="up")
    sess_p, points = _run(day, scale="points")
    sess_pct, percent = _run(day, scale="percent")
    assert assign_regime(sess_p.width) == "R1"
    assert len(points.trades_df) == 1
    # percent width = 160 -> R3 retest limit; price never returns to the edge -> no fill
    assert assign_regime(sess_pct.width) == "R3"
    assert percent.trades_df.empty
