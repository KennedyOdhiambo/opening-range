# Opening Range — NQ Opening Range Regime Model

Systematic implementation of the Opening Range Regime Model (Albañez 2026):
classify each session by the width of the 9:30–10:00 ET opening range into nine
bands, trade the fixed rule for that band. One contract, flat by 16:00/17:00 ET.

Returns are reported in % of $10,000 starting capital, $ alongside.

## Pipeline

```
local parquet (data/cache/NQ_M5.parquet)
  -> ET sessions (paper completeness filter, opening range)
  -> regime R1-R9 (percent scale or point bands)
  -> rule specs R1-R9 (close / stop / limit / OCO entries, stops, targets, management)
  -> intraday engine (paper bar resolution, intrabar path, per-leg costs)
  -> metrics / holdouts / controls / mirror gate / significance / sensitivity
     / walk-forward assignment (notebooks/replicate.ipynb)
```

The pipeline is local-only: `load_ohlc` reads `data/cache/NQ_M5.parquet` and
never touches the network.

**Data.** Databento `NQ.c.0` continuous front-month, `GLBX.MDP3`, 5-min bars
aggregated from `ohlcv-1m` (real volume), 3 Jan 2012 → 28 Dec 2026:
1,042,614 bars, 3,664 complete sessions (3,423 in 2012–2025). The paper's
TradingView continuous series has 3,488 sessions in 2012–2025; the 65-session
delta (-1.9%) is a vendor/continuous-series difference: holidays are absent in
both, while Databento omits some early-close and roll-gap sessions and flagged
2014-06-11/12/13 as reduced quality. All replication deltas below are on the
audited 3,423-session window and are reported, not hidden.

## Run

```bash
uv sync --extra dev
uv run pytest            # 29 tests
uv run ruff check src tests scripts
uv run jupyter lab       # open notebooks/replicate.ipynb, run all
```

Notebook execution is the intended validation path (no CLI). The notebook
slices the paper windows explicitly: 2012–2025 headline/holdouts/controls/
mirror/DSR/sensitivity/walk-forward; 2024–25 and Jan–Nov 2026 point bands.

## Audit fixes (paper/plan alignment)

- **Engine resolution (§3.2):** exits/management now step on 5-min bars
  10:00–12:55, 15-min bars 13:00–15:45, and one hourly bar 16:00–17:00, instead
  of 5-min bars all session.
- **Session completeness:** opening range now requires all six 09:30–09:55 bars
  (not four); `09:30` open is unambiguous.
- **Exit labels:** moved stops report `breakeven`/`lock` separately from initial
  `stop`; flip is its own label.
- **Deflated Sharpe / PSR:** corrected per-period Sharpe with Lo-style skew/
  excess-kurtosis denominator (Bailey & López de Prado); annualized Sharpe only
  for display. 2012–25 fees DSR=0.950 at 89 trials, flat50 ~0.943 at 2 trials
  (Sharpe-based, identical for NQ and MNQ).
- **R8 tuning:** flip lock (+200 → +100) lives in `config.yaml`; unused
  `flip_be_at_pts` removed.
- **Mirror gate:** per-era p-values added (2012–14, 2015–20, 2021–23, 2024–25,
  2026 Jan–Nov).
- **Missing plan experiments implemented:** `validation/sensitivity.py`
  (band-edge sweep, drawdown reshuffle, concentration, slippage tolerance) and
  `validation/walk_forward.py` (yearly per-band rule assignment, selection after
  fees only, scored after slippage).

## Findings — 1 MNQ on a $10,000 account (2012–2025)

Test position throughout: **1 MNQ (Micro E-mini Nasdaq-100, $2/point)**, **$10,000
starting capital**. MNQ profile: point or percent bands, $1.50 fees per leg,
costs under fees-only, flat $5, and price-scaled `max($1, $5 × open/22,000)` slippage.

### Headline realistic scenario — point bands + price-scaled slippage

- 2012–25: 2,812 trades, net **+$25,478 (+254.8%)**, ending **$35,478**, CAGR
  9.8%, Sharpe 0.97, PF 1.26, win rate 42%, avg trade +$9.06, max consecutive
  losses 16, 57% profitable years, 55% profitable months, longest underwater
  3,127 days.
- Account path: **no ruin**; minimum equity **$7,434** on 2018-03-22; max drawdown
  **$2,603 = 26.0% of $10k**.
- Recent windows: 2024–25 +$10,571 (311 trades, Sharpe 1.71); Jan–Nov 2026
  +$10,826 (140 trades, Sharpe 2.90).
- Controls (2012–25, point + price-scaled, 1 MNQ): ORRM +$25,478; no-split
  +$6,097; 3-band +$8,174; plain breakout +$12,074. Mirror p=0.00 overall
  (per-era 0.44 / 0.43 / 0.00 / 0.00). Band-edge shifts retain 39% / 87% / 71% /
  59% (−25 / −10 / +10 / +25 pts); slippage tolerance 4.53 pts/round trip.
- DSR (2012–25): 0.989 / 0.968 / 0.914 at 10 / 25 / 89 trials.

### Other band scales and cost scenarios (1 MNQ, $10k)

The notebook runs the full comparison matrix: percent vs point bands × fees-only
vs flat $5 vs price-scaled slippage × 2012–25 / 2024–25 / Jan–Nov 2026. Holdouts,
controls, mirror gate, DSR, sensitivity, walk-forward and equity curves are all on
the same 1 MNQ, $10,000 basis, plus yearly/monthly returns, regime and exit-reason
tables. Earnings on 1 MNQ are 0.1x the full-size NQ numbers because the contract
multiplier is $2/point vs $20/point.

Not implemented (labelled, not claimed): CLI, buy-and-hold rival, PBO, ES/VXN
follow-ons, 1-min fill rerun, golden-session fixtures. Data audit through Dec
2026 includes sessions after the paper's 30 Nov cutoff; notebook slices them out.

## Layout

```
config.yaml                  every tunable parameter
src/opening_range/
  config.py                  typed config reader
  data/                      schema, local parquet loader, sessions + bar resolution
  signals/                   regimes (width bands), rules (R1-R9 + plain breakout)
  backtest/                  intraday session engine
  validation/                holdouts, mirror, significance, sensitivity, walk-forward
  report/                    % metrics, regime/yearly tables, equity plot
tests/                       synthetic-bar rule/engine/session/validation tests
notebooks/replicate.ipynb    end-to-end paper-window replication + validation
research/                    paper PDF + paper-only summary
```

Full design, replication targets, and decision register: [plan.md](plan.md).
