"""Walk-forward evaluation and yearly rule assignment (paper §7.7).

With the nine width bands fixed, at the start of each year from 2014 to 2025
pick for each band the option (R1-R5, R7, R8 rule, or no trade valued at $0)
with the best after-fee result over that band's prior two calendar years.
"""

from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

from opening_range.backtest.engine import BacktestResult, EngineParams, run_backtest
from opening_range.data.sessions import Session
from opening_range.signals.regimes import REGIME_NAMES, assign_regime

RULE_CANDIDATES: tuple[str, ...] = ("R1", "R2", "R3", "R4", "R5", "R7", "R8")


@dataclass
class WalkForwardResult:
    trades_df: pd.DataFrame
    daily_pnl: pd.Series
    assignments: dict[int, dict[str, str | None]]


def rolling_walk_forward(
    sessions: list[Session], in_sample_years: int = 2, out_of_sample_years: int = 1
) -> list[tuple[int, list[Session], list[Session]]]:
    """Calendar-year rolling (out_year, train_sessions, test_sessions) splits."""
    years = sorted({s.date.year for s in sessions})
    windows = []
    y = years[0] + in_sample_years
    while y + out_of_sample_years - 1 <= years[-1]:
        train = [s for s in sessions if y - in_sample_years <= s.date.year < y]
        test = [s for s in sessions if y <= s.date.year < y + out_of_sample_years]
        if train and test:
            windows.append((y, train, test))
        y += out_of_sample_years
    return windows


def select_rules(
    sessions: list[Session], year: int, fee_params: EngineParams
) -> dict[str, str | None]:
    """Best after-fee rule per band over sessions in ``year - 2`` and ``year - 1``."""
    prior = [s for s in sessions if year - 2 <= s.date.year <= year - 1]
    by_band: dict[str, list[Session]] = {r: [] for r in REGIME_NAMES}
    for sess in prior:
        by_band[assign_regime(sess.width)].append(sess)
    chosen: dict[str, str | None] = {}
    for band in REGIME_NAMES:
        band_sessions = by_band[band]
        best_rule: str | None = None
        best_net = 0.0  # no trade is valued at $0; a rule must be profitable
        if band_sessions:
            for candidate in RULE_CANDIDATES:
                res = run_backtest(
                    band_sessions, mapping={band: candidate}, params=fee_params
                )
                net = float(res.trades_df["net_usd"].sum()) if not res.trades_df.empty else 0.0
                if net > best_net:
                    best_net, best_rule = net, candidate
        chosen[band] = best_rule
    return chosen


def apply_assignments(
    sessions: list[Session],
    assignments: dict[int, dict[str, str | None]],
    params: EngineParams,
) -> BacktestResult:
    """Run sessions year by year with each year's effective-rule map."""
    trades_parts: list[pd.DataFrame] = []
    daily_parts: list[pd.Series] = []
    for year in sorted({s.date.year for s in sessions}):
        year_sessions = [s for s in sessions if s.date.year == year]
        mapping = assignments.get(year, {})
        res = run_backtest(year_sessions, mapping=mapping, params=params)
        if not res.trades_df.empty:
            trades_parts.append(res.trades_df)
        daily_parts.append(res.daily_pnl)
    trades = (
        pd.concat(trades_parts, ignore_index=True)
        if trades_parts
        else run_backtest([], params=params).trades_df
    )
    daily = pd.concat(daily_parts).sort_index()
    return BacktestResult(trades, daily)


def walk_forward_assignment(
    sessions: list[Session],
    start_year: int = 2014,
    end_year: int = 2025,
    trade_params: EngineParams | None = None,
    profile: str | None = None,
) -> WalkForwardResult:
    """Select rules yearly by after-fee prior-two-year result, trade next year.

    Selection is always after fees only (paper §7.7); ``trade_params`` controls
    the cost scenario used to score the out-of-sample year (default config).
    """
    select_params = EngineParams.from_config(profile=profile)
    select_params.slippage_scenario = "fees_only"
    assignments: dict[int, dict[str, str | None]] = {}
    for year in range(start_year, end_year + 1):
        assignments[year] = select_rules(sessions, year, select_params)
    trade_sessions = [s for s in sessions if start_year <= s.date.year <= end_year]
    params = trade_params or EngineParams.from_config(profile=profile)
    result = apply_assignments(trade_sessions, assignments, params)
    return WalkForwardResult(result.trades_df, result.daily_pnl, assignments)
