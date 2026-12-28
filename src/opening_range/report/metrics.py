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


def _max_equity_drawdown(daily_pnl: pd.Series, starting_capital: float) -> dict:
    """Equity path starting at ``starting_capital``: USD DD, ruin and durations."""
    if daily_pnl.empty:
        return {
            "ending_equity_usd": starting_capital,
            "min_equity_usd": starting_capital,
            "min_equity_date": None,
            "account_blown": False,
            "first_blown_date": None,
            "max_drawdown_usd": 0.0,
            "max_drawdown_pct": 0.0,
            "longest_drawdown_days": 0,
            "time_in_drawdown_pct": 0.0,
        }
    equity = starting_capital + daily_pnl.cumsum()
    first_date = daily_pnl.index[0] - pd.Timedelta(days=1)
    full_eq = pd.concat([pd.Series([starting_capital], index=[first_date]), equity])
    peak = full_eq.cummax()
    dd = peak - full_eq
    blown = equity[equity <= 0]
    # longest calendar span from a peak to the latest un-recovered date
    peak_val = -np.inf
    peak_date = first_date
    longest = 0
    for dt, val in full_eq.items():
        if val >= peak_val:
            peak_val, peak_date = float(val), dt
        else:
            longest = max(longest, int((dt - peak_date).days))
    min_date = equity.idxmin() if equity.min() < starting_capital else None
    return {
        "ending_equity_usd": float(equity.iloc[-1]),
        "min_equity_usd": float(min(starting_capital, equity.min())),
        "min_equity_date": min_date.date().isoformat() if min_date is not None else None,
        "account_blown": bool(not blown.empty),
        "first_blown_date": blown.index[0].date().isoformat() if not blown.empty else None,
        "max_drawdown_usd": float(dd.max()),
        "max_drawdown_pct": 100.0 * float(dd.max()) / starting_capital if starting_capital else 0.0,
        "longest_drawdown_days": int(longest),
        "time_in_drawdown_pct": float(100.0 * (dd > 0).mean()),
    }


def _streak(values: np.ndarray, positive: bool) -> int:
    best = cur = 0
    for v in values:
        hit = v > 0 if positive else v <= 0
        cur = cur + 1 if hit else 0
        best = max(best, cur)
    return best


def account_stats(
    trades: pd.DataFrame, daily_pnl: pd.Series, starting_capital: float = 10000.0
) -> dict[str, object]:
    """Comprehensive live-account simulation stats with a fixed starting capital.

    Fixed 1-contract sizing: account equity = starting_capital + cumulative net $.
    Reports account ruin if equity touches zero (1 NQ margin is much larger than
    $10k, so this is a stress/account view, not a position-sizing recommendation).
    """
    total = float(daily_pnl.sum()) if not daily_pnl.empty else 0.0
    n_days = len(daily_pnl)
    dd = _max_equity_drawdown(daily_pnl, starting_capital)
    ending = float(dd["ending_equity_usd"])
    years = max(n_days / 252.0, 1e-9)
    cagr = ((ending / starting_capital) ** (1.0 / years) - 1.0) * 100.0 if ending > 0 else -100.0
    daily = daily_pnl.to_numpy(dtype=float)
    sr = sharpe_ratio(daily_pnl)
    downside = daily[daily < 0]
    sortino = (
        float(daily.mean() / downside.std(ddof=1) * np.sqrt(252))
        if len(downside) > 1 and downside.std(ddof=1) > 0
        else 0.0
    )
    vol = float(daily.std(ddof=1) * np.sqrt(252)) if len(daily) > 1 else 0.0
    out: dict[str, object] = {
        "starting_capital_usd": starting_capital,
        "ending_equity_usd": ending,
        "net_usd": total,
        "net_return_pct": 100.0 * total / starting_capital,
        "cagr_pct": cagr,
        "years": years,
        **dd,
        "daily_vol_usd": vol,
        "daily_vol_pct": 100.0 * vol / starting_capital,
        "sharpe": sr,
        "sortino": sortino,
        "calmar": cagr / dd["max_drawdown_pct"] if dd["max_drawdown_pct"] > 0 else 0.0,
        "sessions": n_days,
        "trades": len(trades),
        "trades_per_year": len(trades) / years,
        "pct_profitable_days": 100.0 * float((daily > 0).mean()) if len(daily) else 0.0,
        "pct_profitable_months": 0.0,
        "pct_profitable_years": 0.0,
        "best_day_usd": float(daily.max()) if len(daily) else 0.0,
        "worst_day_usd": float(daily.min()) if len(daily) else 0.0,
    }
    if not daily_pnl.empty:
        months = daily_pnl.groupby(pd.PeriodIndex(daily_pnl.index, freq="M")).sum()
        years_s = daily_pnl.groupby(daily_pnl.index.year).sum()
        out["pct_profitable_months"] = 100.0 * float((months > 0).mean())
        out["pct_profitable_years"] = 100.0 * float((years_s > 0).mean())
        out["best_month_usd"] = float(months.max())
        out["worst_month_usd"] = float(months.min())
        out["best_year_usd"] = float(years_s.max())
        out["worst_year_usd"] = float(years_s.min())
    if not trades.empty:
        pnl = trades["net_usd"].to_numpy(dtype=float)
        wins, losses = pnl[pnl > 0], pnl[pnl <= 0]
        gross_wins = float(wins.sum())
        gross_losses = abs(float(losses.sum()))
        long_mask = trades["direction"] == "long"
        out.update(
            {
                "win_rate": float(len(wins) / len(pnl)),
                "gross_wins_usd": gross_wins,
                "gross_losses_usd": gross_losses,
                "avg_trade_usd": float(pnl.mean()),
                "avg_win_usd": float(wins.mean()) if len(wins) else 0.0,
                "avg_loss_usd": float(losses.mean()) if len(losses) else 0.0,
                "payoff_ratio": float(wins.mean() / abs(losses.mean()))
                if len(wins) and len(losses) and losses.mean() != 0
                else 0.0,
                "profit_factor": gross_wins / gross_losses if gross_losses else float("inf"),
                "largest_win_usd": float(pnl.max()),
                "largest_loss_usd": float(pnl.min()),
                "max_consecutive_wins": _streak(pnl, True),
                "max_consecutive_losses": _streak(pnl, False),
                "long_trades": int(long_mask.sum()),
                "short_trades": int((~long_mask).sum()),
                "long_net_usd": float(trades.loc[long_mask, "net_usd"].sum()),
                "short_net_usd": float(trades.loc[~long_mask, "net_usd"].sum()),
            }
        )
    return out


def exit_reason_table(trades: pd.DataFrame, capital: float = 10000.0) -> pd.DataFrame:
    if trades.empty:
        return pd.DataFrame(columns=["exit_reason", "trades", "net_usd", "net_pct", "avg_usd", "win_rate"])
    g = trades.groupby("exit_reason")["net_usd"]
    out = pd.DataFrame(
        {
            "trades": g.size(),
            "net_usd": g.sum(),
            "avg_usd": g.mean(),
            "win_rate": g.apply(lambda x: float((x > 0).mean())),
        }
    )
    out["net_pct"] = 100.0 * out["net_usd"] / capital
    return out.sort_values("net_usd", ascending=False).reset_index()


def comparison_table(
    scenarios: dict[str, tuple[pd.DataFrame, pd.Series]], capital: float = 10000.0
) -> pd.DataFrame:
    """One row per scenario with the key account/risk/return stats."""
    keep = [
        "trades",
        "win_rate",
        "profit_factor",
        "net_usd",
        "net_return_pct",
        "ending_equity_usd",
        "cagr_pct",
        "sharpe",
        "sortino",
        "max_drawdown_usd",
        "max_drawdown_pct",
        "longest_drawdown_days",
        "account_blown",
        "first_blown_date",
        "avg_trade_usd",
        "payoff_ratio",
        "max_consecutive_losses",
        "pct_profitable_months",
        "pct_profitable_years",
        "trades_per_year",
    ]
    rows = []
    for label, (trades, daily) in scenarios.items():
        stats = account_stats(trades, daily, starting_capital=capital)
        row = {"scenario": label}
        row.update({k: stats.get(k) for k in keep})
        row["account_blown"] = bool(stats.get("account_blown"))
        rows.append(row)
    out = pd.DataFrame(rows)
    if "win_rate" in out:
        out["win_rate"] = (out["win_rate"] * 100.0).round(1)
    return out


def yearly_returns_table(
    trades: pd.DataFrame, daily_pnl: pd.Series, capital: float = 10000.0
) -> pd.DataFrame:
    """Per-year P&L, account return, trade count, win rate, max DD within year."""
    if daily_pnl.empty:
        return pd.DataFrame()
    rows = []
    for year, daily in daily_pnl.groupby(daily_pnl.index.year):
        sub = trades[pd.DatetimeIndex(trades["session_date"]).year == year] if not trades.empty else trades
        eq = capital + daily.cumsum()
        peak = eq.cummax()
        mdd = float((peak - eq).max()) if len(eq) else 0.0
        net = float(daily.sum())
        rows.append(
            {
                "year": int(year),
                "sessions": len(daily),
                "trades": len(sub),
                "net_usd": net,
                "return_on_start_pct": 100.0 * net / capital,
                "end_equity_if_standalone": capital + net,
                "win_rate": float((sub["net_usd"] > 0).mean()) if len(sub) else 0.0,
                "max_dd_usd": mdd,
                "max_dd_pct": 100.0 * mdd / capital,
            }
        )
    return pd.DataFrame(rows)


def monthly_returns_table(daily_pnl: pd.Series, capital: float = 10000.0) -> pd.DataFrame:
    """Calendar-month P&L as % of starting capital, years as rows, months as columns."""
    if daily_pnl.empty:
        return pd.DataFrame()
    monthly = daily_pnl.groupby(pd.PeriodIndex(daily_pnl.index, freq="M")).sum()
    pct = 100.0 * monthly / capital
    out = pct.to_frame("ret")
    out["year"] = [p.year for p in out.index]
    out["month"] = [p.month for p in out.index]
    table = out.pivot(index="year", columns="month", values="ret")
    table.columns = [
        pd.Timestamp(2024, m, 1).strftime("%b") for m in table.columns
    ]
    return table.round(2)
