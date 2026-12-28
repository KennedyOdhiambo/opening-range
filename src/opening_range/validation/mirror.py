"""Mirror-direction coin test (paper §7.1).

Every leg is re-simulated in the opposite direction from the same entry
time/price, with stop/target mirrored around entry and the same management
distances and time-out. Drawing each leg at random from itself or its mirror
gives the no-directional-skill distribution: p = share of draws whose total
net $ P&L reaches the model's total.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from opening_range.backtest.engine import (
    EngineParams,
    _scan_exit,
    _simulate_spec,
    _trade_record,
)
from opening_range.data.sessions import Session
from opening_range.signals.regimes import assign_regime
from opening_range.signals.rules import plain_breakout_spec, session_specs


def _legs(sessions, mapping, plain_breakout, params: EngineParams):
    out = []
    for sess in sessions:
        assigned = assign_regime(sess.width)
        if plain_breakout:
            specs = plain_breakout_spec(sess)
        else:
            eff = mapping.get(assigned, assigned) if mapping else assigned
            specs = session_specs(sess, assigned, eff) if eff is not None else []
        for spec in specs:
            out.extend(
                (sess, s, ts, st, res)
                for s, ts, st, res in _simulate_spec(sess, spec, params, sess.exec_bars)
            )
    return out


def _mirror_leg(sess, spec, entry_ts, st, params: EngineParams):
    entry = float(st["entry_price"])
    mst = dict(st)
    mst["direction"] = -int(st["direction"])
    mst["stop_price"] = (
        2 * entry - float(st["stop_price"]) if st.get("stop_price") is not None else None
    )
    if st.get("target_price") is not None:
        mst["target_price"] = 2 * entry - float(st["target_price"])
    mst["flip"] = False
    res = _scan_exit(sess, mst, sess.exec_bars)
    mspec = dict(spec)
    return _trade_record(sess, mspec, entry_ts, mst, res, params)["net_usd"]


def mirror_test(
    sessions: list[Session],
    mapping: dict[str, str] | None = None,
    plain_breakout: bool = False,
    draws: int = 2000,
    seed: int = 0,
    params: EngineParams | None = None,
) -> dict:
    params = params or EngineParams.from_config()
    legs = _legs(sessions, mapping, plain_breakout, params)
    orig = np.array(
        [_trade_record(s, sp, ts, st, res, params)["net_usd"] for s, sp, ts, st, res in legs]
    )
    mir = np.array([_mirror_leg(s, sp, ts, st, params) for s, sp, ts, st, res in legs])
    rng = np.random.default_rng(seed)
    picks = rng.random((draws, len(legs))) < 0.5 if len(legs) else np.empty((draws, 0))
    totals = np.where(picks, mir, orig).sum(axis=1) if len(legs) else np.zeros(draws)
    total = float(orig.sum()) if len(legs) else 0.0
    dates = np.array([s.date for s, *_ in legs])
    eras = [
        ("2012-14", "2012-01-01", "2014-12-31"),
        ("2015-20", "2015-01-01", "2020-12-31"),
        ("2021-23", "2021-01-01", "2023-12-31"),
        ("2024-25", "2024-01-01", "2025-12-31"),
        ("2026", "2026-01-01", "2026-11-30"),
    ]
    era_p: dict[str, float] = {}
    for label, start, end in eras:
        s_date = pd.Timestamp(start).date()
        e_date = pd.Timestamp(end).date()
        mask = (dates >= s_date) & (dates <= e_date)
        if not mask.any():
            era_p[label] = 1.0
            continue
        era_total = float(orig[mask].sum())
        era_totals = (
            np.where(picks[:, mask], mir[mask], orig[mask]).sum(axis=1)
            if len(legs)
            else np.zeros(draws)
        )
        era_p[label] = float((era_totals >= era_total).mean())
    return {
        "n_legs": len(legs),
        "model_net_usd": total,
        "model_net_pct": 100.0 * total / params.capital_per_contract,
        "median_draw_usd": float(np.median(totals)) if len(totals) else 0.0,
        "p95_draw_usd": float(np.percentile(totals, 95)) if len(totals) else 0.0,
        "best_draw_usd": float(totals.max()) if len(totals) else 0.0,
        "p_value": float((totals >= total).mean()) if len(legs) else 1.0,
        "era_p_values": era_p,
        "draws": totals,
    }
