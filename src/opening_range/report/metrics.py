"""Percentage-first metrics: % of capital per contract, $ alongside."""

from __future__ import annotations

import numpy as np
import pandas as pd

from opening_range.validation.significance import sharpe_ratio


def _max_dd_usd(daily_pnl: pd.Series) -> float:
    if daily_pnl.empty:
        return 0.0
    equity = np.concatenate(([0.0], daily_pnl.cumsum().to_numpy(dtype=float)))
    return float((np.maximum.accumulate(equity) - equity).max())


def metrics_table(
    trades: pd.DataFrame, daily_pnl: pd.Series, capital: float = 50000.0
) -> pd.DataFrame:
    total = float(daily_pnl.sum()) if not daily_pnl.empty else 0.0
    gross = float(trades["gross_usd"].sum()) if not trades.empty else 0.0
    costs = float(trades["costs_usd"].sum()) if not trades.empty else 0.0
    mdd = _max_dd_usd(daily_pnl)
    years = max(len(daily_pnl) / 252.0, 1e-9)
    prof_years = (
        float((daily_pnl.groupby(daily_pnl.index.year).sum() > 0).mean() * 100.0)
        if not daily_pnl.empty
        else 0.0
    )
    months = daily_pnl.groupby(pd.PeriodIndex(daily_pnl.index, freq="M")).sum()
    prof_months = float((months > 0).mean() * 100.0) if not months.empty else 0.0
    rows: list[tuple[str, float]] = [
        ("sessions", float(len(daily_pnl))),
        ("n_trades", float(len(trades))),
        ("gross_usd_total", gross),
        ("costs_usd_total", costs),
        ("gross_pct_total", 100.0 * gross / capital),
        ("costs_pct_total", 100.0 * costs / capital),
        ("net_pct_total", 100.0 * total / capital),
        ("net_pct_per_year", 100.0 * total / capital / years),
        ("net_usd_total", total),
        ("pct_profitable_years", prof_years),
        ("pct_profitable_months", prof_months),
        (
            "vol_pct_per_year",
            100.0 * float(daily_pnl.std(ddof=1)) * np.sqrt(252) / capital
            if len(daily_pnl) > 1
            else 0.0,
        ),
        ("sharpe_daily", sharpe_ratio(daily_pnl)),
        ("max_drawdown_pct", 100.0 * mdd / capital),
        ("max_drawdown_usd", mdd),
    ]
    if not trades.empty:
        pnl = trades["net_usd"].to_numpy(dtype=float)
        wins, losses = pnl[pnl > 0], pnl[pnl <= 0]
        rows += [
            ("win_rate", float(len(wins) / len(pnl))),
            ("avg_win_pct", 100.0 * float(wins.mean()) / capital if len(wins) else 0.0),
            ("avg_loss_pct", 100.0 * float(losses.mean()) / capital if len(losses) else 0.0),
            (
                "profit_factor",
                float(wins.sum() / abs(losses.sum())) if losses.sum() != 0 else float("inf"),
            ),
        ]
    return pd.DataFrame(rows, columns=["metric", "value"])


def regime_table(trades: pd.DataFrame, capital: float = 50000.0) -> pd.DataFrame:
    if trades.empty:
        return pd.DataFrame(columns=["assigned_regime", "trades", "win_rate", "net_pct", "net_usd"])
    g = trades.groupby("assigned_regime")["net_usd"]
    out = pd.DataFrame(
        {
            "trades": g.size(),
            "net_usd": g.sum(),
            "win_rate": trades.groupby("assigned_regime")["net_usd"].apply(
                lambda x: float((x > 0).mean())
            ),
        }
    )
    out["net_pct"] = 100.0 * out["net_usd"] / capital
    return out.reset_index()


def yearly_table(
    trades: pd.DataFrame, daily_pnl: pd.Series, capital: float = 50000.0
) -> pd.DataFrame:
    if daily_pnl.empty:
        return pd.DataFrame(columns=["year", "sessions", "net_pct", "net_usd"])
    yearly = daily_pnl.groupby(daily_pnl.index.year).sum()
    out = pd.DataFrame(
        {
            "sessions": daily_pnl.groupby(daily_pnl.index.year).size(),
            "net_usd": yearly,
        }
    )
    out["net_pct"] = 100.0 * out["net_usd"] / capital
    if not trades.empty:
        out["trades"] = trades.groupby(pd.DatetimeIndex(trades["session_date"]).year).size()
        out["trades"] = out["trades"].fillna(0).astype(int)
    return out.reset_index().rename(columns={"index": "year"})
