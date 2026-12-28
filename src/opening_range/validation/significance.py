"""Statistical significance: Sharpe confidence intervals and deflated Sharpe.

A backtest number is evidence only with an error bar. Sharpe CI (Lo 2002) says
how wide the bar is; the deflated Sharpe (Bailey & Lopez de Prado 2014) further
discounts for how many parameter combinations were tried to get it.
"""

from __future__ import annotations

import math

import numpy as np
import pandas as pd
from scipy import stats

EULER_GAMMA = 0.5772156649015329


def sharpe_ratio(returns: pd.Series, periods_per_year: float = 252.0) -> float:
    r = returns.dropna().to_numpy(dtype=float)
    if len(r) < 2 or r.std(ddof=1) == 0:
        return 0.0
    return float(r.mean() / r.std(ddof=1) * np.sqrt(periods_per_year))


def sharpe_confidence_interval(
    returns: pd.Series, confidence: float = 0.95, periods_per_year: float = 252.0
) -> tuple[float, float, float]:
    """(sharpe, lower, upper): two-sided normal CI with Lo's standard error."""
    r = returns.dropna().to_numpy(dtype=float)
    sr = sharpe_ratio(returns, periods_per_year)
    if len(r) < 2 or r.std(ddof=1) == 0:
        return sr, sr, sr
    sr_period = float(r.mean() / r.std(ddof=1))
    se_period = float(np.sqrt((1.0 + 0.5 * sr_period**2) / len(r)))
    z = float(stats.norm.ppf(0.5 + confidence / 2.0))
    scale = float(np.sqrt(periods_per_year))
    return sr, sr - z * se_period * scale, sr + z * se_period * scale


def deflated_sharpe(
    returns: pd.Series, n_trials: int, periods_per_year: float = 252.0
) -> tuple[float, float]:
    """(annualized Sharpe, DSR): probability the true Sharpe is above zero after
    allowing for the best of ``n_trials`` independent trials (Bailey & Lopez de
    Prado 2014), using the series' sample length, skew and kurtosis."""
    r = returns.dropna().to_numpy(dtype=float)
    sr_ann = sharpe_ratio(returns, periods_per_year)
    if len(r) < 3 or r.std(ddof=1) == 0 or n_trials < 1:
        return 0.0, 0.0
    sr = float(r.mean() / r.std(ddof=1))
    skew = float(stats.skew(r))
    kurt = float(stats.kurtosis(r, fisher=False))  # raw kurtosis, normal = 3
    var_sr = (1.0 - skew * sr + 0.25 * (kurt - 1.0) * sr**2) / (len(r) - 1.0)
    if var_sr <= 0.0:
        return sr_ann, 0.0
    sigma = math.sqrt(var_sr)
    if n_trials == 1:
        sr_star = 0.0
    else:
        z1 = float(stats.norm.ppf(1.0 - 1.0 / n_trials))
        z2 = float(stats.norm.ppf(1.0 - 1.0 / (n_trials * math.e)))
        sr_star = sigma * ((1.0 - EULER_GAMMA) * z1 + EULER_GAMMA * z2)
    return sr_ann, float(stats.norm.cdf((sr - sr_star) / sigma))


def significance_report(
    returns: pd.Series,
    n_trials: int = 50,
    confidence: float = 0.95,
    min_trades: int = 20,
) -> dict[str, float | bool]:
    sr, lo, hi = sharpe_confidence_interval(returns, confidence)
    _, psr = deflated_sharpe(returns, n_trials)
    n = int(returns.dropna().shape[0])
    return {
        "n": float(n),
        "sharpe": sr,
        "ci_low": lo,
        "ci_high": hi,
        "deflated_psr": psr,
        "enough_data": n >= min_trades and lo > 0,
    }
