"""Conservative position sizing on trade records.

Policies are deliberately simple and pre-specified so they do not fit the
sample:

- ``exposure``: fixed fraction of the base $2/pt CFD position (scales all P&L
  and costs linearly).
- ``constant_risk``: size each trade from the distance between actual entry
  and its initial protective stop so the loss at the stop is a fixed fraction
  of starting capital, capped at ``max_exposure`` times the base position.
  This uses the strategy's existing stop, not a fitted volatility parameter.
"""

from __future__ import annotations

import pandas as pd

from opening_range.backtest.engine import BacktestResult


def size_multipliers(
    trades: pd.DataFrame,
    policy: str = "exposure",
    exposure: float = 1.0,
    risk_pct: float = 0.01,
    capital: float = 10000.0,
    max_exposure: float = 1.0,
) -> pd.Series:
    """Return position-size multipliers relative to the base $2/pt position."""
    if trades.empty:
        return pd.Series(dtype=float)
    if policy == "exposure":
        return pd.Series(float(exposure), index=trades.index, dtype=float)
    if policy != "constant_risk":
        raise ValueError(f"Unknown sizing policy: {policy}")
    if "risk_usd_1x" not in trades.columns:
        raise ValueError("constant_risk sizing requires a risk_usd_1x column")
    risk = trades["risk_usd_1x"].astype(float)
    target = float(risk_pct) * float(capital)
    safe_risk = risk.where(risk > 0)
    raw = target / safe_risk
    mult = raw.clip(upper=float(max_exposure)).fillna(float(max_exposure))
    return mult.astype(float)


def apply_sizing(
    trades: pd.DataFrame,
    daily_pnl: pd.Series,
    policy: str = "exposure",
    exposure: float = 1.0,
    risk_pct: float = 0.01,
    capital: float = 10000.0,
    max_exposure: float = 1.0,
) -> BacktestResult:
    """Scale trade P&L/costs and rebuild daily P&L on the same session index."""
    if trades.empty:
        return BacktestResult(trades.copy(), daily_pnl.copy())
    mult = size_multipliers(
        trades,
        policy=policy,
        exposure=exposure,
        risk_pct=risk_pct,
        capital=capital,
        max_exposure=max_exposure,
    )
    sized = trades.copy()
    sized["size_mult"] = mult
    scale_cols = [
        c
        for c in (
            "gross_usd",
            "costs_usd",
            "net_usd",
            "spread_usd",
            "commission_usd",
            "total_cost_usd",
        )
        if c in sized.columns
    ]
    for col in scale_cols:
        sized[col] = sized[col].astype(float) * mult
    sized["net_pct"] = 100.0 * sized["net_usd"] / float(capital)
    by_date = sized.groupby("session_date")["net_usd"].sum()
    idx = pd.DatetimeIndex(pd.to_datetime(daily_pnl.index.date))
    daily = by_date.reindex(idx.date, fill_value=0.0)
    daily.index = daily_pnl.index
    return BacktestResult(sized, daily.astype(float))


def sizing_summary(result: BacktestResult) -> dict:
    """Average size and risk statistics for a sized result."""
    trades = result.trades_df
    if trades.empty:
        return {"trades": 0, "avg_size_mult": 0.0, "max_size_mult": 0.0}
    out = {
        "trades": int(len(trades)),
        "avg_size_mult": float(trades["size_mult"].mean()),
        "median_size_mult": float(trades["size_mult"].median()),
        "max_size_mult": float(trades["size_mult"].max()),
    }
    if "risk_usd_1x" in trades.columns:
        out["avg_risk_usd"] = float((trades["risk_usd_1x"].abs() * trades["size_mult"]).mean())
        out["max_risk_usd"] = float((trades["risk_usd_1x"].abs() * trades["size_mult"]).max())
    return out
