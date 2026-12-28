from __future__ import annotations

import numpy as np
import pandas as pd
import pytest
from conftest import make_day, make_frame

from opening_range.backtest.engine import EngineParams, run_backtest
from opening_range.config import get_config
from opening_range.data.schema import validate_ohlc
from opening_range.data.sessions import build_sessions
from opening_range.report.metrics import (
    account_stats,
    comparison_table,
    exit_reason_table,
    metrics_table,
    monthly_returns_table,
    regime_table,
    yearly_returns_table,
)
from opening_range.validation.holdouts import score_window, verdict
from opening_range.validation.mirror import mirror_test
from opening_range.validation.significance import (
    deflated_sharpe,
    sharpe_confidence_interval,
    sharpe_ratio,
)

FEES = EngineParams(slippage_scenario="fees_only")


def test_config_has_all_regimes():
    cfg = get_config()
    for name in [f"R{i}" for i in range(1, 10)]:
        assert cfg.get(f"regimes.{name}.rule")
    assert cfg.get("regimes.R1.target_pts") == 250
    assert cfg.get("regimes.R8.target_pts") == 450
    assert cfg.get("backtest.capital_per_contract") == 10000.0


def test_mnq_profile_is_0_1x_nq():
    nq = EngineParams.from_config("NQ")
    mnq = EngineParams.from_config("MNQ")
    assert mnq.contract_multiplier == pytest.approx(nq.contract_multiplier * 0.1)
    assert mnq.fees_per_trade == pytest.approx(nq.fees_per_trade * 0.1)
    assert mnq.slippage_flat == pytest.approx(nq.slippage_flat * 0.1)
    assert mnq.slippage_scaled_base == pytest.approx(nq.slippage_scaled_base * 0.1)
    assert mnq.slippage_scaled_floor == pytest.approx(nq.slippage_scaled_floor * 0.1)
    mnq.slippage_scenario = nq.slippage_scenario = "price_scaled"
    assert mnq.costs_usd(22000.0) * 10 == pytest.approx(nq.costs_usd(22000.0))


def test_schema_rejects_duplicates():
    df = make_frame(make_day("2024-01-02", width=80, mode="up"))
    dup = pd.concat([df, df.iloc[:1]])
    with pytest.raises(ValueError):
        validate_ohlc(dup)


def test_metrics_pct():
    sess = build_sessions(make_frame(make_day("2024-01-02", width=80, mode="up")), scale="points")
    res = run_backtest(sess, params=FEES)
    m = metrics_table(res.trades_df, res.daily_pnl)
    d = dict(zip(m["metric"], m["value"], strict=False))
    assert d["n_trades"] == 1
    assert d["net_usd_total"] == pytest.approx(4985.0)
    assert d["net_pct_total"] == pytest.approx(4985.0 / 10000 * 100)
    assert regime_table(res.trades_df)["assigned_regime"].tolist() == ["R1"]


def test_account_stats_10k_and_ruin():
    dates = pd.date_range("2024-01-01", periods=5, freq="B")
    daily = pd.Series([1000.0, -12000.0, 2000.0, -500.0, 300.0], index=dates)
    trades = pd.DataFrame(
        {
            "session_date": [d.date() for d in dates],
            "direction": ["long", "short", "long", "long", "short"],
            "net_usd": [1000.0, -12000.0, 2000.0, -500.0, 300.0],
            "exit_reason": ["target", "stop", "lock", "stop", "time"],
        }
    )
    st = account_stats(trades, daily, starting_capital=10000.0)
    assert st["net_usd"] == pytest.approx(-9200.0)
    assert st["ending_equity_usd"] == pytest.approx(800.0)
    assert st["account_blown"] is True
    assert st["first_blown_date"] == "2024-01-02"  # 10000 + 1000 - 12000 < 0
    assert st["max_drawdown_usd"] == pytest.approx(12000.0)
    assert st["max_drawdown_pct"] == pytest.approx(120.0)
    assert st["max_consecutive_losses"] == 1
    assert st["long_net_usd"] == pytest.approx(2500.0)
    assert st["short_net_usd"] == pytest.approx(-11700.0)
    comp = comparison_table({"s": (trades, daily)}, capital=10000.0)
    assert comp.iloc[0]["net_return_pct"] == pytest.approx(-92.0)
    assert bool(comp.iloc[0]["account_blown"]) is True
    exits = exit_reason_table(trades, capital=10000.0)
    assert set(exits["exit_reason"]) == {"target", "stop", "lock", "time"}
    assert len(yearly_returns_table(trades, daily, capital=10000.0)) == 1
    assert len(monthly_returns_table(daily, capital=10000.0)) == 1


def test_holdout_scoring_and_verdicts():
    dates = pd.date_range("2024-01-01", periods=20, freq="B")
    daily = pd.Series(100.0, index=dates)
    trades = pd.DataFrame(
        {
            "session_date": [d.date() for d in dates],
            "net_usd": 100.0,
        }
    )
    row = score_window(daily, trades, "2024-01-01", "2024-12-31")
    assert row["net_pct"] == pytest.approx(2000 / 10000 * 100)
    assert row["trades"] == 20
    assert verdict(-1, -2, 0.5) == "FAIL"
    assert verdict(5, -1, 0.9) == "WEAK PASS"
    assert verdict(5, 2, 1.3) == "PASS"
    assert verdict(5, 2, 1.1) == "UNCLASSIFIED"


def test_mirror_test_runs():
    sess = build_sessions(make_frame(make_day("2024-01-02", width=80, mode="up")), scale="points")
    out = mirror_test(sess, draws=20, seed=1, params=FEES)
    assert out["n_legs"] == 1
    assert out["model_net_usd"] == pytest.approx(4985.0)
    assert 0.0 <= out["p_value"] <= 1.0


def test_significance_known_series():
    rng = np.random.default_rng(0)
    r = pd.Series(rng.normal(0.001, 0.01, 1260))
    sr = sharpe_ratio(r)
    assert sr > 0
    _, psr = deflated_sharpe(r, n_trials=10)
    assert 0.0 <= psr <= 1.0


def test_sharpe_ci_is_annualized_not_tiny():
    rng = np.random.default_rng(1)
    r = pd.Series(rng.normal(0.001, 0.01, 1000))
    sr, lo, hi = sharpe_confidence_interval(r)
    assert lo < sr < hi
    # ~0.7 annualized SE on 1000 days, not the ~0.03 you get from annualized SR / sqrt(T)
    assert hi - lo > 0.5


def test_deflated_sharpe_falls_with_trials():
    rng = np.random.default_rng(2)
    r = pd.Series(rng.normal(0.001, 0.01, 1000))
    _, p1 = deflated_sharpe(r, n_trials=1)
    _, p10 = deflated_sharpe(r, n_trials=10)
    _, p100 = deflated_sharpe(r, n_trials=100)
    assert p1 >= p10 >= p100
    assert 0.0 <= p100 <= 1.0
