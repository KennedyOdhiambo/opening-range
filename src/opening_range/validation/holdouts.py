"""Era/holdout scoring with the paper's pre-set criteria.

PASS = profitable after slippage with profit factor (after slippage) >= 1.2
WEAK PASS = profitable after fees but not after slippage
FAIL = unprofitable after fees
UNCLASSIFIED = profitable after slippage with PF < 1.2 (fits none of the paper's bands)
All returns as % of capital per contract.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

ERAS = [
    ("2012-14", "2012-01-01", "2014-12-31"),
    ("2015-20", "2015-01-01", "2020-12-31"),
    ("2012-20", "2012-01-01", "2020-12-31"),
    ("2021-23", "2021-01-01", "2023-12-31"),
    ("2024-25", "2024-01-01", "2025-12-31"),
    ("2026", "2026-01-01", "2026-11-30"),
    ("2012-25", "2012-01-01", "2025-12-31"),
]


def _pf(net: np.ndarray) -> float:
    wins = net[net > 0].sum()
    losses = -net[net < 0].sum()
    return float(wins / losses) if losses > 0 else float("inf")


def score_window(
    daily_pnl: pd.Series, trades: pd.DataFrame, start: str, end: str, capital: float = 50000.0
) -> dict:
    s = pd.Timestamp(start).date()
    e = pd.Timestamp(end).date()
    daily = daily_pnl[(daily_pnl.index.date >= s) & (daily_pnl.index.date <= e)]
    net = float(daily.sum())
    if len(daily) > 1 and daily.std(ddof=1) > 0:
        sharpe = float(daily.mean() / daily.std(ddof=1) * np.sqrt(252))
    else:
        sharpe = 0.0
    equity = np.concatenate(([0.0], daily.cumsum().to_numpy(dtype=float)))
    max_dd = float((np.maximum.accumulate(equity) - equity).max()) if len(daily) else 0.0
    leg_net = (
        trades.loc[
            (trades["session_date"] >= s) & (trades["session_date"] <= e), "net_usd"
        ].to_numpy(dtype=float)
        if not trades.empty
        else np.array([])
    )
    return {
        "start": start,
        "end": end,
        "sessions": int(len(daily)),
        "trades": int(len(leg_net)),
        "net_usd": net,
        "net_pct": 100.0 * net / capital,
        "profit_factor": _pf(leg_net) if len(leg_net) else 0.0,
        "sharpe": sharpe,
        "max_dd_usd": max_dd,
        "max_dd_pct": 100.0 * max_dd / capital,
    }


def verdict(fees_pct: float, slip_pct: float, pf_slip: float) -> str:
    if fees_pct <= 0:
        return "FAIL"
    if slip_pct > 0 and pf_slip >= 1.2:
        return "PASS"
    if slip_pct > 0:
        return "UNCLASSIFIED"
    return "WEAK PASS"


def era_table(results: dict[str, object], capital: float = 50000.0) -> pd.DataFrame:
    """results: {scenario_label: BacktestResult}. One row per era/scenario."""
    rows = []
    for label, res in results.items():
        for era, s, e in ERAS:
            row = score_window(res.daily_pnl, res.trades_df, s, e, capital)
            row["era"] = era
            row["scenario"] = label
            rows.append(row)
    cols = [
        "era",
        "scenario",
        "sessions",
        "trades",
        "net_pct",
        "profit_factor",
        "sharpe",
        "max_dd_pct",
    ]
    return pd.DataFrame(rows)[cols] if rows else pd.DataFrame(columns=cols)
