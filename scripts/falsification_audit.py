"""Falsification stress-test for the MNQ $10k realistic scenario.

Run from project root:
    .venv/bin/python scripts/falsification_audit.py
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from opening_range.backtest.engine import EngineParams, run_backtest
from opening_range.config import PROJECT_ROOT
from opening_range.data.loader import load_ohlc
from opening_range.data.sessions import build_sessions
from opening_range.signals.regimes import REGIME_NAMES
from opening_range.validation.sensitivity import band_edge_sweep
from opening_range.validation.significance import deflated_sharpe
from opening_range.validation.walk_forward import walk_forward_assignment

CAPITAL = 10000.0
DRAWS = 2000


def _params() -> EngineParams:
    p = EngineParams.from_config(profile="MNQ")
    p.slippage_scenario = "price_scaled"
    p.capital_per_contract = CAPITAL
    return p


def _max_dd(path: np.ndarray) -> float:
    equity = np.r_[CAPITAL, CAPITAL + np.cumsum(path)]
    return float((np.maximum.accumulate(equity) - equity).max())


def _block_bootstrap(values: np.ndarray, block: int, draws: int, seed: int) -> None:
    rng = np.random.default_rng(seed)
    n = len(values)
    nets, mdds, sharpe, ruin = [], [], [], []
    for _ in range(draws):
        chunks = []
        while sum(len(c) for c in chunks) < n:
            start = rng.integers(0, n - block + 1)
            chunks.append(values[start : start + block])
        path = np.concatenate(chunks)[:n]
        nets.append(path.sum())
        mdds.append(_max_dd(path))
        sharpe.append(path.mean() / path.std(ddof=1) * np.sqrt(252))
        ruin.append(bool((CAPITAL + np.cumsum(path) <= 0).any()))
    print(f"block={block:2d}  net 5/50/95% "
          f"{np.percentile(nets, [5, 50, 95]).round(0)}  "
          f"P(net>0)={np.mean(np.array(nets) > 0):.3f}  "
          f"Sharpe 5/50/95% {np.percentile(sharpe, [5, 50, 95]).round(2)}  "
          f"DD med/95% {np.median(mdds):.0f}/{np.percentile(mdds, 95):.0f}  "
          f"ruin={np.mean(ruin):.4f}")


def main() -> None:
    df = load_ohlc("NQ", granularity="M5", cache_dir=PROJECT_ROOT / "data" / "cache")
    sessions = [
        s for s in build_sessions(df, scale="points") if 2012 <= s.date.year <= 2025
    ]
    params = _params()
    res = run_backtest(sessions, params=params)
    trades, daily = res.trades_df, res.daily_pnl
    total = float(daily.sum())

    print("=== HEADLINE: points + price_scaled, 1 MNQ, $10k, 2012-25 ===")
    print(f"trades={len(trades)} net=${total:,.0f} "
          f"ret={100 * total / CAPITAL:.1f}% "
          f"avg/trade=${trades.net_usd.mean():.2f} "
          f"avg cost=${trades.costs_usd.mean():.2f}")

    print("\n=== YEARLY DEPENDENCE ===")
    yearly = daily.groupby(daily.index.year).sum()
    print(yearly.round(0).to_string())
    print(f"positive years: {(yearly > 0).sum()}/{len(yearly)}")
    print(f"2012-20 net=${daily[daily.index.year <= 2020].sum():,.0f}; "
          f"2021-25 net=${daily[daily.index.year >= 2021].sum():,.0f}")
    for drop in ([2022], [2022, 2024], [2021, 2022, 2023, 2024, 2025]):
        ex = yearly.drop([y for y in drop if y in yearly.index])
        print(f"exclude {drop}: net=${ex.sum():,.0f} "
              f"({100 * ex.sum() / CAPITAL:.1f}%) positive={int((ex > 0).sum())}/{len(ex)}")

    print("\n=== MONTHLY CONCENTRATION ===")
    monthly = daily.groupby(pd.PeriodIndex(daily.index, freq="M")).sum()
    ordered_m = monthly.sort_values(ascending=False)
    for n in (1, 3, 5, 10, 20):
        top = ordered_m.head(n).sum()
        print(f"top{n:2d} months: ${top:,.0f} ({100 * top / total:.1f}% of net), "
              f"net ex=${total - top:,.0f}")
    print("top 5 months:", {str(k): round(v) for k, v in ordered_m.head(5).items()})

    print("\n=== DAILY / TRADE TAIL CONCENTRATION ===")
    daily_sorted = daily.sort_values(ascending=False)
    trade_sorted = trades.net_usd.sort_values(ascending=False)
    for n in (1, 5, 10, 20, 50):
        print(f"ex-top{n:2d} days: ${total - daily_sorted.head(n).sum():,.0f} | "
              f"ex-top{n:2d} trades: ${total - trade_sorted.head(n).sum():,.0f}")
    k = max(1, int(np.ceil(0.05 * len(trade_sorted))))
    print(f"top1% days share={100 * daily_sorted.head(max(1, len(daily) // 100)).sum() / total:.1f}%")
    print(f"top5% trades share={100 * trade_sorted.head(k).sum() / total:.1f}%; "
          f"ex-top5% trades net=${total - trade_sorted.head(k).sum():,.0f}")
    print(f"median trade=${trade_sorted.median():.2f} mean=${trade_sorted.mean():.2f} "
          f"skew={trade_sorted.skew():.2f}")
    cols = ["session_date", "assigned_regime", "direction", "entry_price",
            "exit_price", "exit_reason", "net_usd"]
    print("top 10 trades:\n" + trades.nlargest(10, "net_usd")[cols].to_string(index=False))

    print("\n=== REGIME DEPENDENCE ===")
    reg = trades.groupby("assigned_regime").net_usd.agg(["count", "sum", "mean"])
    reg["share_pct"] = 100 * reg["sum"] / total
    print(reg.round(1).to_string())
    for band in REGIME_NAMES:
        out = run_backtest(sessions, mapping={band: None}, params=params)
        print(f"exclude {band}: net=${out.daily_pnl.sum():,.0f} trades={len(out.trades_df)}")

    print("\n=== COST STRESS (extra $/trade) ===")
    gross, costs, n = trades.gross_usd.sum(), trades.costs_usd.sum(), len(trades)
    for extra in (0, 1, 2, 3, 5, 7, 9):
        net = gross - costs - extra * n
        print(f"+${extra}/trade -> net=${net:,.0f} ({100 * net / CAPITAL:.1f}%)")
    print(f"breakeven extra=${trades.net_usd.mean():.2f}/trade "
          f"({trades.net_usd.mean() / 2:.2f} NQ pts, "
          f"{trades.net_usd.mean() / 0.5:.1f} MNQ ticks)")

    print("\n=== ROLLING 3-YEAR ===")
    for y in range(2014, 2026):
        print(f"{y - 2}-{y}: ${yearly.loc[y - 2 : y].sum():,.0f}")

    print("\n=== BAND-EDGE SHIFT ===")
    print(band_edge_sweep(sessions, scenario="price_scaled", profile="MNQ").round(1).to_string(index=False))

    print("\n=== WALK-FORWARD (2014-25) ===")
    wf = walk_forward_assignment(sessions, 2014, 2025, trade_params=params, profile="MNQ")
    frozen = run_backtest([s for s in sessions if s.date.year >= 2014], params=params)
    wf_y = wf.daily_pnl.groupby(wf.daily_pnl.index.year).sum()
    fr_y = frozen.daily_pnl.groupby(frozen.daily_pnl.index.year).sum()
    print(f"walk-forward net=${wf.daily_pnl.sum():,.0f} trades={len(wf.trades_df)} "
          f"positive={int((wf_y > 0).sum())}/12")
    print("WF yearly:", {int(k): round(v) for k, v in wf_y.items()})
    print(f"frozen net=${frozen.daily_pnl.sum():,.0f} trades={len(frozen.trades_df)} "
          f"positive={int((fr_y > 0).sum())}/12")
    print("frozen yearly:", {int(k): round(v) for k, v in fr_y.items()})

    print("\n=== BOOTSTRAP (2000 draws) ===")
    values = daily.to_numpy(dtype=float)
    for block in (1, 5, 20, 60):
        _block_bootstrap(values, block, DRAWS, seed=42 + block)
    rng = np.random.default_rng(7)
    year_draws = rng.choice(yearly.to_numpy(), size=(20000, len(yearly)), replace=True)
    sums = year_draws.sum(axis=1)
    print(f"year bootstrap net 5/50/95% {np.percentile(sums, [5, 50, 95]).round(0)} "
          f"P(net>0)={np.mean(sums > 0):.3f}")

    print("\n=== SIGNIFICANCE ===")
    for nt in (1, 10, 25, 89, 100, 130, 1000, 10000):
        print(f"DSR @ {nt:5d} trials = {deflated_sharpe(daily, nt)[1]:.4f}")


if __name__ == "__main__":
    main()
