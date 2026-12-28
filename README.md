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
  for display. 2012–25 fees DSR=0.950 at 89 trials, flat50 ~0.943 at 2 trials.
- **R8 tuning:** flip lock (+200 → +100) lives in `config.yaml`; unused
  `flip_be_at_pts` removed.
- **Mirror gate:** per-era p-values added (2012–14, 2015–20, 2021–23, 2024–25,
  2026 Jan–Nov).
- **Missing plan experiments implemented:** `validation/sensitivity.py`
  (band-edge sweep, drawdown reshuffle, concentration, slippage tolerance) and
  `validation/walk_forward.py` (yearly per-band rule assignment, selection after
  fees only, scored after slippage).

## Findings on audited data (2012–2025, percent scale; % on $10k starting capital)

| Scenario | Trades | Net $ | Net % | Sharpe | PF | Max DD $ | Paper net $ |
|---|---:|---:|---:|---:|---:|---:|---:|
| fees_only | 2,133 | +227,122 | +454.2% | 1.01 | 1.36 | 27,117 | +243,856 |
| flat50 | 2,133 | +120,472 | +240.9% | 0.54 | 1.17 | 61,714 | +136,406 |
| price_scaled | 2,133 | +180,693 | +361.4% | 0.80 | 1.28 | 29,493 | +196,901 |

Point bands: 2024–25 fees +$120,325 (311 trades, Sharpe 1.95), flat50
+$104,775 (Sharpe 1.70); Jan–Nov 2026 fees +$117,080 (140 trades, Sharpe 3.13),
flat50 +$110,080. Paper targets: 2024–25 fees +$126,065 (313 trades, Sharpe
2.02); 2026 fees +$120,895 (143 trades).

Holdouts (paper criteria): 2012–14 **FAIL** (fees -4.9%, slip -52.0%);
2015–20 **WEAK PASS** (fees +64.7%, slip -28.2%, PF slip 0.94); pooled 2012–20
WEAK PASS (fees +59.8%, slip -80.2%); 2021–23 PASS; 2024–25 PASS; full 2012–25
**UNCLASSIFIED** (profitable after slip but PF slip 1.17 < 1.2).

Controls (2012–25): no-split fees +$113,702 / slip -$46,548; 3-band fees
+$136,341 / slip -$4,359; plain 30-min breakout fees +$193,530 / slip +$29,580
(vs ORRM slip +$120,472). Direction beats random: overall p=0.00 (0/2,000
draws); per-era p 0.36 / 0.05 / 0.01 / 0.01; 2026 p=1.0.

Robustness: band-edge ±10/±25 retains 96%/96%/72%/35% of slip profit;
reshuffle actual max DD $61,714 (2.4% of shuffles worse); top-10 sessions = 70%
of slip net, net excluding top-20 = -$16,262; slippage tolerance 2.82 pts/round
trip. Walk-forward assignment 2014–25 flat50: +$183,191 (2,641 trades,
+366.4%) vs frozen +$120,472 (2012–25) — close to paper's "+$188,132 vs
+$157,709 (2014–25)" comparison.

### Realistic live test position: 1 MNQ, $10,000 account

Notebook headline test position: **1 MNQ (Micro E-mini, $2/point)** with point
bands + price-scaled slippage `max($1, $5 × open/22,000)` + $1.50 fees/leg
(`MNQ` config profile = 0.1x NQ costs), **$10,000 starting capital**.

- 2012–25: 2,812 trades, net **+$25,478 (+254.8%)**, ending **$35,478**, CAGR
  9.8%, Sharpe 0.97, PF 1.26, win 42%, avg trade +$9.06, max consecutive losses
  16, 57% profitable years, 55% profitable months, longest underwater 3,127 days.
- Account path: **no ruin**; minimum equity **$7,434** on 2018-03-22; max drawdown
  **$2,603 = 26.0% of $10k**.
- Full-size NQ on the same $10k (warning, comparison only): net +$254,782 but
  **blown on 2013-09-11**; min equity −$15,659; max DD $26,029 = 260% of $10k.
- Recent windows (1 MNQ, point + price-scaled): 2024–25 +$10,571 (311 trades,
  Sharpe 1.71); Jan–Nov 2026 +$10,826 (140 trades, Sharpe 2.90).
- Controls (2012–25, 1 MNQ + point + price-scaled): ORRM +$25,478; no-split
  +$6,097; 3-band +$8,174; plain breakout +$12,074. Mirror p=0.00 overall
  (per-era 0.44 / 0.43 / 0.00 / 0.00). Band-edge shifts retain 39% / 87% / 71% /
  59% (−25 / −10 / +10 / +25 pts); slippage tolerance 4.53 pts/round trip.
- DSR (2012–25 MNQ test): 0.989 / 0.968 / 0.914 at 10 / 25 / 89 trials.

The notebook compares every scale (percent/points) × profile (NQ/MNQ) × cost ×
window combination on the $10k account basis, with yearly/monthly/regime/exit
tables, controls, mirror, significance, sensitivity, walk-forward and equity curves.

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
