from __future__ import annotations

import pandas as pd
import pytest
from conftest import make_day, make_frame

from opening_range.backtest.bidask import build_bid_ask_sessions, run_backtest_bidask
from opening_range.backtest.engine import EngineParams, run_backtest
from opening_range.backtest.sizing import apply_sizing, size_multipliers
from opening_range.data.sessions import build_sessions


def _zero_cost_params() -> EngineParams:
    return EngineParams(
        fees_per_trade=0.0, slippage_scenario="fees_only", contract_multiplier=2.0
    )


def _ask_from_bid(bid: pd.DataFrame, spread: float = 0.0) -> pd.DataFrame:
    ask = bid.copy()
    for col in ("open", "high", "low", "close"):
        ask[col] = ask[col] + spread
    return ask


def test_bidask_matches_single_price_when_spread_zero():
    day = make_day("2024-01-02", width=80, mode="up")
    bid_df = make_frame(day)
    ask_df = make_frame(_ask_from_bid(day, 0.0))
    bid_sessions = build_sessions(bid_df, scale="points")
    ba_sessions = build_bid_ask_sessions(bid_df, ask_df, scale="points")
    params = _zero_cost_params()
    base = run_backtest(bid_sessions, params=params)
    ba = run_backtest_bidask(ba_sessions, params=params)
    assert len(base.trades_df) == len(ba.trades_df) == 1
    assert ba.trades_df["net_usd"].tolist() == pytest.approx(base.trades_df["net_usd"].tolist())
    assert ba.trades_df["exit_reason"].tolist() == base.trades_df["exit_reason"].tolist()


def test_gap_through_short_stop_fills_at_open():
    day = make_day("2024-01-02", width=120, mode="lock_r2")
    bid_df = make_frame(day)
    ask_df = make_frame(_ask_from_bid(day, 0.0))
    params = _zero_cost_params()
    base = run_backtest(build_sessions(bid_df, scale="points"), params=params).trades_df
    ba = run_backtest_bidask(
        build_bid_ask_sessions(bid_df, ask_df, scale="points"), params=params
    ).trades_df
    assert base.iloc[0]["exit_price"] == pytest.approx(21950.0)
    assert ba.iloc[0]["exit_price"] == pytest.approx(21975.0)
    assert ba.iloc[0]["net_usd"] < base.iloc[0]["net_usd"]


def test_bidask_long_pays_spread_at_ask_entry():
    day = make_day("2024-01-02", width=80, mode="up")
    bid_df = make_frame(day)
    ask_df = make_frame(_ask_from_bid(day, 1.0))
    bid_sessions = build_sessions(bid_df, scale="points")
    ba_sessions = build_bid_ask_sessions(bid_df, ask_df, scale="points")
    params = _zero_cost_params()
    base = run_backtest(bid_sessions, params=params)
    ba = run_backtest_bidask(ba_sessions, params=params)
    base_t = base.trades_df.iloc[0]
    ba_t = ba.trades_df.iloc[0]
    assert ba_t["direction"] == "long"
    assert ba_t["entry_ask"] - ba_t["entry_bid"] == pytest.approx(1.0)
    assert ba_t["net_usd"] == pytest.approx(base_t["net_usd"] - 1.0 * 2.0)
    assert ba_t["spread_usd"] == pytest.approx(1.0 * 2.0)
    assert ba_t["risk_usd_1x"] > 0


def test_bidask_short_pays_spread_at_ask_exit():
    day = make_day("2024-01-02", width=120, mode="lock_r2")
    bid_df = make_frame(day)
    ask_df = make_frame(_ask_from_bid(day, 1.0))
    bid_sessions = build_sessions(bid_df, scale="points")
    ba_sessions = build_bid_ask_sessions(bid_df, ask_df, scale="points")
    params = _zero_cost_params()
    base = run_backtest(bid_sessions, params=params)
    ba = run_backtest_bidask(ba_sessions, params=params)
    base_t = base.trades_df.iloc[0]
    ba_t = ba.trades_df.iloc[0]
    assert ba_t["direction"] == "short"
    # Short exits on ask; lock stop triggers at the same level but one point worse.
    assert ba_t["net_usd"] < base_t["net_usd"]
    assert ba_t["spread_usd"] == pytest.approx(1.0 * 2.0)


def test_risk_sizing_exposure_and_constant_risk():
    trades = pd.DataFrame(
        {
            "session_date": [pd.Timestamp("2024-01-02").date()] * 3,
            "net_usd": [10.0, 20.0, 30.0],
            "gross_usd": [12.0, 22.0, 32.0],
            "costs_usd": [2.0, 2.0, 2.0],
            "risk_usd_1x": [200.0, 50.0, 400.0],
        }
    )
    daily = pd.Series([60.0], index=pd.DatetimeIndex(["2024-01-02"]))
    half = apply_sizing(trades, daily, policy="exposure", exposure=0.5)
    assert half.trades_df["net_usd"].tolist() == pytest.approx([5.0, 10.0, 15.0])
    assert half.daily_pnl.iloc[0] == pytest.approx(30.0)
    assert half.trades_df["size_mult"].tolist() == pytest.approx([0.5, 0.5, 0.5])

    mult = size_multipliers(trades, policy="constant_risk", risk_pct=0.01, capital=10000.0)
    assert mult.tolist() == pytest.approx([0.5, 1.0, 0.25])
    cr = apply_sizing(trades, daily, policy="constant_risk", risk_pct=0.01, capital=10000.0)
    assert cr.daily_pnl.iloc[0] == pytest.approx(5.0 + 20.0 + 7.5)
    assert (cr.trades_df["risk_usd_1x"] * cr.trades_df["size_mult"]).max() <= 100.0 + 1e-9
