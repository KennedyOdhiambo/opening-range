"""Robustness experiments: band-edge shifts, drawdown reshuffles, concentration."""

from __future__ import annotations

import copy
from contextlib import contextmanager

import numpy as np
import pandas as pd

from opening_range.backtest.engine import EngineParams, run_backtest
from opening_range.config import get_config
from opening_range.data.sessions import Session
from opening_range.signals.regimes import assign_regime

DEFAULT_SHIFTS = (-25, -10, 0, 10, 25)


@contextmanager
def shifted_band_edges(shift: float):
    """Temporarily shift every configurable width edge by ``shift`` points."""
    cfg = get_config()
    original = copy.deepcopy(cfg._data["regimes"])
    try:
        for spec in cfg._data["regimes"].values():
            for key in ("min_width", "max_width"):
                if key in spec and spec[key] != float("inf"):
                    spec[key] = float(spec[key]) + shift
        yield
    finally:
        cfg._data["regimes"] = original


def band_edge_sweep(
    sessions: list[Session],
    shifts: tuple[float, ...] = DEFAULT_SHIFTS,
    scenario: str = "flat50",
    profile: str | None = None,
) -> pd.DataFrame:
    """Run the model with all band edges shifted; report retained profit."""
    baseline_assignments = [assign_regime(s.width) for s in sessions]
    baseline_net = None
    rows = []
    for shift in shifts:
        params = EngineParams.from_config(profile=profile)
        params.slippage_scenario = scenario
        with shifted_band_edges(shift):
            res = run_backtest(sessions, params=params)
            assigned = [assign_regime(s.width) for s in sessions]
        net = float(res.daily_pnl.sum())
        if shift == 0:
            baseline_net = net
        rows.append(
            {
                "shift": shift,
                "trades": len(res.trades_df),
                "net_usd": net,
                "sessions_changed": int(
                    sum(a != b for a, b in zip(baseline_assignments, assigned, strict=False))
                ),
            }
        )
    out = pd.DataFrame(rows)
    base = out.loc[out["shift"] == 0, "net_usd"].iloc[0] if baseline_net is None else baseline_net
    out["retained_pct"] = 100.0 * out["net_usd"] / base if base else np.nan
    return out


def slippage_tolerance_points(
    trades: pd.DataFrame, start: str | None = None, end: str | None = None,
    multiplier: float = 20.0,
) -> float:
    """Average after-fee P&L per trade, expressed in NQ points ($20/pt)."""
    t = trades
    if t.empty:
        return 0.0
    if start is not None:
        t = t[t["session_date"] >= pd.Timestamp(start).date()]
    if end is not None:
        t = t[t["session_date"] <= pd.Timestamp(end).date()]
    return float(t["net_usd"].mean() / multiplier) if not t.empty else 0.0


def max_drawdown_usd(daily_pnl: pd.Series) -> float:
    if daily_pnl.empty:
        return 0.0
    equity = np.concatenate(([0.0], daily_pnl.cumsum().to_numpy(dtype=float)))
    peak = np.maximum.accumulate(equity)
    return float((peak - equity).max())


def reshuffle_drawdown_odds(
    daily_pnl: pd.Series,
    draws: int = 10000,
    seed: int = 0,
    thresholds: tuple[float, ...] = (40000.0, 60000.0),
    chunk: int = 500,
) -> dict[str, float]:
    """Permute daily P&L (same trades/path total) and compare max drawdowns."""
    values = daily_pnl.to_numpy(dtype=float)
    actual = max_drawdown_usd(daily_pnl)
    if values.size == 0:
        return {"actual_mdd_usd": 0.0, "median_mdd_usd": 0.0, "share_worse_pct": 0.0}
    rng = np.random.default_rng(seed)
    mdd = np.empty(draws, dtype=float)
    for start in range(0, draws, chunk):
        stop = min(start + chunk, draws)
        batch = rng.permuted(np.tile(values, (stop - start, 1)), axis=1)
        equity = np.concatenate(
            (np.zeros((stop - start, 1)), np.cumsum(batch, axis=1)), axis=1
        )
        peak = np.maximum.accumulate(equity, axis=1)
        mdd[start:stop] = (peak - equity).max(axis=1)
    out = {
        "actual_mdd_usd": actual,
        "median_mdd_usd": float(np.median(mdd)),
        "share_worse_pct": float(100.0 * (mdd > actual).mean()),
    }
    for threshold in thresholds:
        out[f"share_gt_{int(threshold)}_pct"] = float(100.0 * (mdd > threshold).mean())
    return out


def concentration_report(
    trades: pd.DataFrame, daily_pnl: pd.Series, top_sessions: tuple[int, ...] = (10, 20)
) -> dict[str, object]:
    """Top-session concentration, best-5%-of-trades share, exit-reason split."""
    total = float(daily_pnl.sum())
    ordered = daily_pnl.sort_values(ascending=False)
    out: dict[str, object] = {"net_usd": total}
    for n in top_sessions:
        top = float(ordered.head(n).sum())
        out[f"top{n}_session_share_pct"] = 100.0 * top / total if total else np.nan
        out[f"net_excl_top{n}_usd"] = total - top
    if not trades.empty:
        pnl = trades["net_usd"].sort_values(ascending=False)
        k = max(1, int(np.ceil(0.05 * len(pnl))))
        out["best5pct_trades_share_pct"] = (
            100.0 * float(pnl.head(k).sum()) / total if total else np.nan
        )
        exits = trades.groupby("exit_reason")["net_usd"].agg(["count", "sum"]).reset_index()
        out["exit_reasons"] = exits
    return out
