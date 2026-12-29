# Opening Range

Implementation and replication study of the **Opening Range Regime Model (ORRM)** from Albañez (2026), *The Opening Range Regime Model*.

The model classifies each Nasdaq-100 futures session by the width of the 09:30–10:00 ET opening range into nine volatility regimes. Each regime has one fixed trade rule: follow the break, fade a failed break, wait for a retest, take the first touch, check the hourly close, or stand aside. One position is held per session, with fixed stops/targets and time exits, flat by the close.

## Model

- **Instrument:** NQ / MNQ futures (CME).
- **Opening range:** 09:30–10:00 ET, using all six 5-minute bars.
- **Regimes:** R1–R9, defined by opening-range width in index points or as a percentage of the open.
- **Rules:** R1–R8 assign follow, fade, retest, first-touch, hour-check, or fade-then-flip logic; R6 and R9 stand aside.
- **Execution:** one position at a time per session, bar-by-bar path with stop/target/breakeven/lock management, flat by 16:00/17:00 ET.
- **Costs:** fees per trade plus selectable slippage: fees-only, flat per-trade, or price-scaled `max(floor, base × open / reference_price)`.
- **Position profile:** full-size NQ and Micro E-mini MNQ profiles; the account study uses 1 MNQ and a $10,000 starting capital.

## Data

Local Databento `NQ.c.0` continuous front-month data (`GLBX.MDP3`), 1-minute bars aggregated to 5 minutes.

- Range: 2012-01-03 to 2026-12-28
- 1,042,614 five-minute bars
- 3,664 complete sessions; 3,423 in the 2012–2025 paper window
- The paper's TradingView series has 3,488 sessions in 2012–2025. The 65-session gap is documented as a vendor/continuous-series difference (early closes, roll gaps, reduced-quality days); holidays are absent in both.

The pipeline is local-only and performs no network requests.

## Quick start

```bash
uv sync --extra dev
uv run pytest
uv run ruff check src tests scripts
uv run jupyter lab
```

Open from the project root:

- `notebooks/replicate.ipynb` — backtest, monthly/yearly/regime/exit stats, holdouts, controls, mirror test, significance, sensitivity, walk-forward, equity curve
- `notebooks/falsification_audit.ipynb` — concentration, outlier, regime-dependence, cost-stress, bootstrap and overfitting checks
- `notebooks/cfd_analysis.ipynb` — Dukascopy `USATECH.IDX/USD` M5 study under the CFD profile: percent-scale 2012–2025 headline, point-band 2024–2025/2026 design windows, constant-spread vs trade-level bid/ask execution, risk sizing, and locked forward paper log

The standalone audit is also available as:

```bash
.venv/bin/python scripts/falsification_audit.py
```

## Results (2012–2025)

### 1 MNQ on $10,000 — point bands + price-scaled slippage

MNQ profile: $2/point, $1.50 fees per leg, price-scaled slippage `max($1, $5 × open / 22,000)`.

- 2,812 trades
- Net: **+$25,478 (+254.8%)**, ending equity **$35,478**
- CAGR 9.8%, Sharpe 0.97, profit factor 1.26, win rate 42%
- Max drawdown **$2,603 (26.0%)**, no account ruin; minimum equity $7,434
- Year dependence: 2012–2020 **−$1,458**; 2021–2025 **+$26,936**
- Concentration: top 10 months = 64% of net; top 20 trades ≈ 56%; best 5% of trades exceed total net
- Walk-forward re-selection: **+$20,487** vs frozen rules **+$26,272**
- Band-edge shifts: ±10 points retain 87%/71%; ±25 points retain 39%/59%
- Breakeven additional cost: $9.06/trade (4.53 NQ points, 18.1 MNQ ticks)

### Reference — percent scale, 1 NQ, paper convention

The paper reports 2012–2025 percent-scale results of **+$243,856 after fees** and **+$136,406 after $50 slippage**, with 72% of the after-slippage total coming from 2024–2025 (inside the rule-design window) and losses after slippage in 2012–2020. This implementation reproduces the general profile on the audited Databento data; exact figures differ because of the 65-session data gap.

## Repository layout

```
config.yaml                     model, cost and validation parameters
src/opening_range/
  config.py                     local config reader
  data/                         schema, local parquet loader, sessions and bar resolution
  signals/                      width regimes, trade rules, controls
  backtest/                     intraday session engine, bid/ask execution, position sizing
  validation/                   holdouts, mirror test, significance, sensitivity, walk-forward
  report/                       account metrics, tables, charts
tests/                          synthetic rule/engine/session/validation tests
notebooks/                      replication, falsification and CFD analysis notebooks
scripts/falsification_audit.py  standalone audit script
scripts/forward_paper_log.py    update the locked forward CFD paper-trade log
paper_trade_log/                frozen CFD rules snapshot and forward paper-trade records
research/                       paper PDF and strategy summary
falsification_audit.txt         saved audit output
```

## CFD profile and forward paper log

`config.yaml` includes a `CFD` profile for the Dukascopy US 100 Tech Index CFD ($2/point, $10,000 starting capital) and the CFD notebook's cost/execution results. The forward paper log in `paper_trade_log/` uses the frozen live point bands, actual bid/ask fills plus Dukascopy volume commission, and starts 2026-12-29 (empty until new bars arrive). Update it after adding new local bars with:

```bash
.venv/bin/python scripts/forward_paper_log.py
```

The script refuses to append if rule-bearing config sections differ from `paper_trade_log/frozen_rules.json`.

## Limitations

- This is a backtest study, not live trading evidence. The paper's live forward test began 2026-12-01.
- Performance is volatility-state dependent: narrow/low-volatility periods are weak or losing; most profit comes from wide-range, high-volatility sessions.
- Returns are right-tail concentrated: most trades are small losses or breakeven; a small number of large trend/crisis days produce the profit.
- The fine nine-band split, band edges and rule assignment were developed on 2024–2026 data. Results in that window are in-sample, not independent out-of-sample evidence.
- Fixed point bands are calibrated near NQ ≈ 22,000; applying them to much lower historical prices changes the regime mix. The paper uses the percent scale for the long-run record.
- Costs, fills, intraday path assumptions and high-volatility slippage are uncertain.

Hypothetical backtest results only. Not investment advice.
