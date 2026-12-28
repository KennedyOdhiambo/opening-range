# Opening Range Regime Model — Implementation Plan

## 1. Objective

Build a complete research system for the Opening Range Regime Model (ORRM) on
E-mini Nasdaq-100 futures: data acquisition and caching, session construction,
regime classification, rule-based trade generation, an intraday backtest engine,
controls and robustness experiments, statistical validation, and percentage-based
reporting. The system reproduces the published backtest, scores the frozen rules
on pre-specified holdout windows, and produces a documented verdict on whether an
edge survives out-of-sample testing.

Primary reporting unit: **% of allocated capital**, using $50,000 per contract as
the capital base (the paper's convention), with $ per contract (1 NQ = $20/point)
shown alongside.

## 2. Scope

**In scope**

- NQ futures intraday backtest, percent-scale (full history) and point-band
  (2024 onward / live format) variants.
- All nine regimes R1–R9, including both stand-aside bands.
- Controls: no-split, three-band, plain 30-minute breakout, random-direction
  mirror, buy-and-hold.
- Validation: holdout scoring, mirror-direction gate, walk-forward evaluation,
  walk-forward rule assignment, significance/deflated Sharpe, band-edge and
  cost sensitivity, reshuffle drawdown odds, regime/year/month diagnostics.
- Optional follow-on experiments, each gated separately: ES transfer, VXN
  quartile conditioning, probability of backtest overfitting (PBO),
  1-minute fill-path rerun.

**Out of scope**

- Live order execution.
- Rule or band-edge tuning on holdout data.
- Instruments other than NQ (ES only as a transfer check).
- Portfolio construction across instruments.

## 3. Strategy specification

Single input per session: width in index points of the 9:30–10:00 ET opening
range. Each band includes its upper bound. Regime assignments by width, with the
fixed rule per band:

| Regime | Width (pts) | Rule | Entry | Stop | Target | Management | Flat |
|---|---|---|---|---|---|---|---|
| R1 | ≤100 | Follow | First 15-min close outside range, closes 10:15–14:00; enter at that close in break direction | Far side of range | +250 pts | Breakeven at +50 | 17:00 ET |
| R2 | 100–150 | Hour fade | First break out by 10:45; if 11:00 close back inside, fade at 11:00 close; otherwise no trade | 50 pts | — | At +150, stop to +50 | 16:00 |
| R3 | 150–175 | Retest follow | Limit at broken edge after first break (by 10:45); expire 11:00 if unfilled | Far side of range | +350 pts | Breakeven at +50 | 17:00 |
| R4 | 175–200 | First touch | Buy stop at range high, sell stop at range low from 10:00, OCO; cancel 11:00 | 200 pts | — | Breakeven at +50 | 17:00 |
| R5 | 200–250 | 11:00 follow | First break by 10:45; enter at 11:00 close only if still outside on break side | 250 pts | +300 pts | At +150, stop to +50 | 16:00 |
| R6 | 250–275 | Stand aside | No trade | — | — | — | — |
| R7 | 275–300 | Hour check | At next clock-hour close (11:00–14:00): outside on break side → follow; inside → fade; beyond other side → no trade | Far end of that hourly bar, min 10 pts | +350 pts | Breakeven at +100 | 16:00 |
| R8 | 300–500 | Fade, then flip | Fade first 15-min close outside (by 13:00). At next hour close: still outside on break side → close fade, follow; otherwise keep fade. No 15-min break by 13:00 → follow first hourly close outside (by 15:00) | Fade 350 pts; follow 150 pts | 450 pts, both legs | Fade: breakeven at +200. Follow: at +200 stop to +100 | 16:00 fade; 17:00 follow |
| R9 | >500 | Stand aside | No trade | — | — | — | — |

Position rules: one contract, one position at a time; R8 legs are sequential and
each leg is a separate trade for cost accounting; no overnight positions;
holidays and early-close sessions excluded; no indicators, prior-day inputs,
news filters, or discretionary elements.

## 4. Data

### 4.1 Instrument and source

- Instrument: CME E-mini Nasdaq-100 futures, continuous front month
  (TradingView `CME_MINI:NQ1!`), 5-minute bars, not back-adjusted. All trades
  close intraday, so roll adjustment does not enter trade P&L.
- Coverage target: Jan 2012–Nov 2026 (paper: 3,716 complete sessions; 3,488
  through Dec 2025). Achievable coverage is established by a data audit before
  signal work begins; the replicated window is the audited window, stated
  explicitly in every report.
- Optional series (follow-on experiments only): `CME_MINI:ES1!` 5-min bars;
  `CBOE:VXN` daily closes.

### 4.2 Session definition

- Storage timezone: UTC. Session logic timezone: America/New_York (DST-aware).
- Session = ET date of the 09:30 open, 09:30–17:00 ET. Pre-09:30 Globex bars are
  excluded from signal generation.
- Complete-session rule (paper): 5-min bars present 10:00–13:00 ET and the
  closing 5-min bar of every quarter-hour 13:00–16:00 ET. Sessions failing the
  rule (holidays, early closes, gaps) are excluded and counted in the data audit.

### 4.3 Ingestion and cache

- TradingView websocket scraper with newest-first paging (`request_more`),
  fetching M5 bars in year-sized slices to reach the full history.
- Symbol mapping lives in `config.yaml`: `NQ: [NQ1!, CME_MINI]`.
- Cache: validated parquet at `data/cache/NQ_M5.parquet` (git-ignored).
- Canonical frame contract: DatetimeIndex `timestamp` (UTC-aware, sorted, unique),
  columns `open, high, low, close, volume` (float64). Validation rejects
  duplicates, missing/non-numeric values, and high < low.
- Ingestion report per fetch: bars retrieved, date range, sessions passed/failed
  the completeness rule, gap list.

## 5. System architecture

```
config.yaml                  every tunable number (no strategy constants in code)
src/opening_range/
  config.py                  typed config reader (from_file / get / section)
  data/
    schema.py                OHLC validation, concat, empty frame
    loader.py                cache paths, fetch dispatch, symbol mapping
    tvws.py                  TradingView websocket history paging
    sessions.py              ET session slicing, completeness filter,
                             opening range, 15-min/hourly close series
  signals/
    regimes.py               width → regime (points and percent scales)
    rules.py                 R1–R9 order intents: entry, stop, target,
                             management triggers, time-out
  backtest/
    engine.py                intraday session engine (fills, costs, P&L)
  validation/
    random_baseline.py       mirror-direction coin test
    walk_forward.py          rolling in-sample → out-of-sample evaluation
    significance.py          Sharpe CI, probabilistic/deflated Sharpe
    sensitivity.py           parameter, cost, and band-edge sweeps
    holdouts.py              era scoring against pre-set pass criteria
    controls.py              no-split, 3-band, plain breakout, buy-and-hold
  report/
    metrics_table.py         percentage-first metrics and era/regime tables
    equity_curve.py          $ and % equity curves, underwater chart
  cli.py                     fetch / signals / backtest / validate / compare
tests/                       one test file per module
research/                    experiment harnesses, results/, logs/
data/cache/                  parquet cache (git-ignored)
reports/                     generated tables and charts (git-ignored)
```

Project tooling: Python 3.12, uv, src layout, `uv_build` backend; runtime
dependencies numpy, pandas, scipy, matplotlib, pyarrow, pyyaml, websocket-client;
dev dependencies pytest and ruff; CLI entry point `opening-range`.

## 6. Configuration

All numbers live in `config.yaml`, grouped by domain:

- `data`: cache directory, TradingView granularity/symbols, fetch paging limits.
- `session`: ET open/close times, completeness requirements, bar aggregation.
- `regimes`: band edges (points and percent), per-regime entry windows,
  stops, targets, breakeven/lock triggers, time-outs.
- `scale`: `percent | points` selection for a run; percent-scale reference
  price 22,000.
- `backtest`: fees per trade ($15), slippage scenario
  (`fees_only | flat50 | price_scaled`), price-scaled formula parameters,
  contract multiplier ($20/pt), capital base per contract ($50,000),
  intrabar path mode.
- `validation`: walk-forward window lengths, deflated-Sharpe trial count,
  mirror-draw count and seed, holdout criteria, band-shift values.
- `report`: output directory, figure size.

## 7. Signal construction

1. Slice each ET session; drop incomplete sessions under the completeness rule.
2. Build the opening range: high/low of 09:30–10:00 ET bars; width = high − low.
3. Build trigger series: 15-minute closes from 10:00 ET; hourly closes
   11:00–16:00 ET; 5-minute bars retained for engine stepping
   (engine resolution: 5-min to 12:55, 15-min 13:00–15:45, hourly 16:00–17:00).
4. Assign regime by width:
   - Points scale: bands as in §3.
   - Percent scale: multiply all session prices by *k* = 22,000 / 09:30 open,
     apply point bands, divide resulting P&L by *k*.
5. Emit order intents per regime rule (§3): entry type (close, stop, limit),
   trigger window, direction, stop price/distance, target, management triggers,
   time-out. R8 emits a fade intent plus a conditional flip instruction.
6. No output at any timestamp uses data after that timestamp; regime is known
   only at 10:00 ET.

Outputs: `signals.csv` (one row per intent/leg: session, regime, scale,
direction, entry type/time/price, stop, target, management levels, time-out)
for inspection and engine input.

## 8. Backtest engine

Event-driven, bar-by-bar over the execution resolution in §7.3.

- **Fills:** close-based entries fill at the signal close. Stop, limit, target,
  and protective-stop orders fill at their price when touched.
- **Intrabar path:** when stop and target lie in the same bar, price travels
  prior close → nearer extreme → far extreme → close, determining which fills
  first (config flag; 1-minute/next-bar variants are follow-on experiments).
- **Order logic:** R4 one-cancels-other with 11:00 expiry; R3 limit expiry
  11:00; R8 sequential legs with flip at the next hour close (each leg logged
  and costed separately).
- **Management:** breakeven moves and lock-profit stop moves trigger on touched
  price; time exits at 16:00 or 17:00 ET per regime; forced flat at session end;
  no position carried across sessions.
- **Costs:** fees $15 per trade; slippage per scenario in §6 (flat $50/trade
  headline stress; price-scaled = max($10, $50 × open/22,000) per trade).
  Costs are charged per completed trade leg.
- **P&L:** points × $20, minus costs; percent-scale runs divide by *k* after
  applying point rules, returning actual dollars at session prices.
- **Outputs:** `trades.csv` (session, regime, leg, direction, entry/exit
  timestamp and price, exit reason ∈ stop/target/time/breakeven/lock,
  gross %, costs %, net % of capital, net $), daily equity series ($ and %),
  per-session records including no-trade sessions for Sharpe denominators.

## 9. Validation experiments

Each experiment is specified in writing (window, criteria, costs) before it is
run, and run once. All results reported in % of $50,000 capital unless stated.

### 9.1 Headline replication (percent scale, 2012–2025)

Targets: 3,488 sessions; 2,149 trades; after fees **+487.7%** cumulative
(Sharpe 1.06, profit factor 1.39, max drawdown −54.8%); after $50 slippage
**+272.8%** (Sharpe 0.59, PF 1.19, max DD −116.1%); price-scaled slippage
**+393.8%**. Win rate 34%; average win 2.6× average loss; 53% long trades.
Point-band variant reported for 2024–25 (target after fees +252.1% cumulative,
Sharpe 2.02) and Jan–Nov 2026 separately, labelled in-window.

### 9.2 Holdout scoring

Criteria: PASS = profitable after slippage with PF-slip ≥ 1.2; WEAK PASS =
profitable after fees only; FAIL = unprofitable after fees.
Windows: 2012–14, 2015–20, pooled 2012–20, 2021–23 (seen, not fitted),
2024–25 (fitting). Targets: 2012–14 FAIL (fees −6.8% cumulative);
2015–20 WEAK PASS (fees +78.8%, slippage −15.5% cumulative);
pooled holdouts fees +72.0%, slippage −68.7% cumulative.

### 9.3 Controls (identical engine, sessions, costs)

- No-split: R1 rule applied every session. Target: +246.5% fees-only,
  −76.0% after $50 slippage cumulative.
- Three-band: ≤150 R1 rule, 150–300 R3 rule, >300 R8 rule, no stand-aside.
  Target: −1.1% cumulative after $50 slippage.
- Plain 30-min breakout, random-direction mirror, buy-and-hold (roll-adjusted).
  Era scoring: model wins an era only if it beats every rival including
  buy-and-hold after slippage (paper result: 0 of 5 eras).

### 9.4 Mirror-direction gate

Each trade mirrored (same entry time/price, stop distance, target, time limit,
opposite side). 2,000 seeded draws; report median, 95th percentile, best draw,
and per-era p-values. The gate runs inside every `backtest` invocation.

### 9.5 Walk-forward evaluation and rule assignment

- Rolling in-sample → out-of-sample windows (config lengths) for any tuning
  claim; minimum trades per window enforced.
- Walk-forward rule assignment: nine bands fixed; at each year start, per band
  select the best of {R1,R2,R3,R4,R5,R7,R8 rules, no-trade} by after-fee result
  over that band's prior-two-year sessions; trade it for the year.
  Target (2014–25, after $50 slippage): +376.3% cumulative vs frozen +315.4%.

### 9.6 Significance

Daily P&L Sharpe with confidence interval; probabilistic and deflated Sharpe
ratio reported at stated effective-trial counts (paper benchmarks: full-period
DSR ≥ 0.95 holds to ≈89 trials after fees, ≈2 trials after slippage; fitting
window ≈130 / ≈45). Trial-count assumptions are printed with every DSR figure.

### 9.7 Sensitivity and robustness

- Band edges: all eight edges shifted together by −25/−10/+10/+25 points
  (percent scale at 22,000); report retained % of headline after-slippage profit
  (targets: 34% / 85% / 98% / 80%) and sessions reassigned.
- Costs: fees-only, flat $50, price-scaled, plus per-era slippage tolerance in
  points per round trip (target full-period: 5.7 pts).
- Monte Carlo reshuffles (10,000, fixed seed): drawdown distribution vs actual.
- Concentration: P&L excluding top-10/top-20 sessions; best-5%-of-trades share;
  exit-reason decomposition (stops/targets/time/breakeven-lock).
- Per-regime and per-year/month tables; regime-mix by year; VXN-quartile
  conditioning and ES transfer as follow-on experiments with own criteria.

## 10. Reporting

- Metrics table (per run): trades, win %, avg win/loss (% of capital),
  gross/fees/slippage/net (% cumulative and %/yr), profit factor, Sharpe
  (daily, √252), max drawdown (% of capital), % profitable months/years.
- Equity curves: $ per contract and % of $50,000 capital (dual series),
  underwater chart in %.
- Era, regime, year, and month tables (CSV + rendered summary), all under
  `reports/` (git-ignored).
- Experiment log: one entry per run under `research/logs/`, results CSVs under
  `research/results/`, recording config, data window, scale, and cost scenario.
- README verdict section: headline replication deltas vs paper targets, holdout
  outcomes, control outcomes — stated in % of capital, with losing windows
  reported at the same prominence as winning windows.

## 11. CLI

```
opening-range fetch NQ --granularity M5 [--start YYYY-MM-DD] [--end YYYY-MM-DD]
opening-range signals NQ [--start ..] [--end ..] [--scale percent|points] [--out signals.csv]
opening-range backtest NQ [--scale ..] [--cost fees_only|flat50|price_scaled] [--start ..] [--end ..]
opening-range validate NQ [--parameter band_shift|cost|..] [--values ..]
opening-range compare            # controls + rivals era table
```

Percentages are the default display unit in all command output.

## 12. Testing

One test file per module. Required coverage:

- `test_schema`: frame contract violations rejected; UTC normalisation.
- `test_loader`: symbol mapping (`CME_MINI:NQ1!`), M5 interval mapping,
  cache round-trip, paging termination.
- `test_sessions`: ET/DST slicing, completeness rule, opening-range build,
  15-min/hourly close alignment, holiday/early-close exclusion.
- `test_regimes`: boundary inclusivity (100.00 → R1; 100.25 → R2), percent-scale
  *k* arithmetic and inverse-P&L scaling.
- `test_rules`: each regime R1–R9 on synthetic bars — trigger windows, entry
  types, no-trade cases, R3 expiry, R4 OCO, R7 hour-check branches,
  R8 fade/flip/fallback branches.
- `test_backtest`: intrabar stop-vs-target ordering, breakeven/lock moves,
  time exits, OCO cancellation, R8 two-leg accounting, per-leg costs under all
  three cost scenarios, one-position-at-a-time enforcement.
- `test_random_baseline`: mirror construction, seeded reproducibility,
  draw-distribution statistics.
- `test_validation`: holdout PASS/WEAK/FAIL criteria, walk-forward window
  generation, Sharpe CI/DSR against known series.
- `test_report`: $ → % of capital conversions.
- `test_config`: every §3 parameter present in config; no strategy constants
  in code (asserted by construction in modules).
- `test_cli`: smoke run of each command on synthetic data.
- Golden sessions from the paper (2026 examples per regime, incl. the R8
  +450-point target trade) reproduced from stored bars.

Quality gates: full pytest suite green; ruff check and format check clean.

## 13. Delivery phases

| Phase | Deliverable | Exit criterion |
|---|---|---|
| 0. Scaffold | Repo layout, pyproject, config skeleton, test harness | `uv sync` succeeds; empty suite green |
| 1. Data | TVWS M5 paging for NQ1!, cache, completeness audit | Session counts by year documented; gaps itemised |
| 2. Sessions & rules | `sessions.py`, `regimes.py`, `rules.py` + tests | Synthetic-bar regime tests pass; boundaries exact |
| 3. Engine | Session engine, costs, % reporting | Golden sessions reproduce; mirror gate operational |
| 4. Replication | Percent-scale headline; point-band 2024–26 | Counts exact on audited data; P&L deltas vs §9.1 itemised |
| 5. Controls & holdouts | §9.2–9.3 era tables | All eras reported, including losing windows |
| 6. Validation | §9.4–9.7 experiments | Verdict based on out-of-sample results only |
| 7. Follow-ons | Walk-forward assignment, PBO, ES, VXN, 1-min rerun | Each pre-specified before running |
| 8. Documentation | README findings, reports/ artefacts, experiment logs | Verdict section complete; figures traceable to configs |

## 14. Acceptance criteria

- Data audit matches paper session counts by era, or every difference is
  documented with cause (vendor, gaps, holidays).
- Percent-scale headline reproduces 2,149 trades and cumulative net return
  within the stated tolerance (§9.1); deviations explained trade-category by
  trade-category.
- Holdout and control tables complete with pre-set criteria applied unchanged.
- Mirror gate, walk-forward, significance, and sensitivity suites run from the
  CLI with recorded configs and seeds.
- Full test suite and lint green; every % figure traceable to a config + data
  window + cost scenario recorded in `research/logs/`.

## 15. Risks and limitations

- **Data depth:** 14 years of M5 bars (~340k+) exceed single-pull paging limits;
  ingestion is the schedule-critical path.
- **Fitting-window dominance:** 72% of the paper's after-slippage profit sits in
  2024–25, inside the design window; holdouts are weak/failing. Replication
  success does not validate the design — out-of-sample scoring decides.
- **Fine-band dependence:** coarse controls (≈0% cumulative) show the result
  lives in the nine-band assignment, the most overfit-prone component.
  Deflated-Sharpe benchmarks (§9.6) quantify the multiple-testing burden.
- **Fill realism:** 5-minute bars with an assumed intrabar path; limit fills on
  touch (R3 effect unmeasured in the paper); no queue modelling; live fills
  differ from backtest fills.
- **Price-level dependence:** point bands are calibrated near NQ = 22,000; at
  materially higher prices the percent/point regime mix diverges (paper's
  pre-set trigger: re-score scales if NQ opens above 35,000).
- **Single market/session:** frozen rules lose after slippage on ES; results do
  not transfer across instruments or sessions without separate validation.
- **Low-volatility regimes:** calmest-quartile sessions (VXN) and narrow-band
  years dominate recent losses; multi-year flat periods are in-sample history.

## 16. Decisions and assumptions register

Defaults below are the values carried into configuration. Each row is amendable;
amendments restart the affected experiment scoring.

| ID | Item | Default |
|---|---|---|
| D1 | NQ data source | TradingView websocket, `CME_MINI:NQ1!`, M5, year-sliced paging |
| D2 | Instrument | NQ futures (paper); NAS100 CFD only as labelled variant |
| D3 | Session clock | America/New_York, 09:30–17:00 ET; UTC storage |
| D4 | Scales | Percent scale headline; point bands 2024–25, 2026, live format |
| D5 | Fill model | Close fills at signal close; touched-price fills; paper intrabar path |
| D6 | Sizing | 1 contract flat ($20/pt) |
| D7 | Capital base for % | $50,000 per contract (paper convention) |
| D8 | Replication tolerance | Exact session/trade counts on audited data; P&L deltas itemised |
| D9 | CLI surface | fetch / signals / backtest / validate / compare |
| D10 | R7 stop reference | Far end of the hourly bar in which the hour-check decision is made (min 10 pts) |
| D11 | Effective trials for DSR | Reported as a table over trial counts; no single assumed value |

## 17. Deliverables manifest

```
plan.md                                  this plan
strategy.md                              tradable spec (from §3, expanded)
README.md                                pipeline, commands, findings, verdict
config.yaml                              all parameters
pyproject.toml / .python-version         uv project (Python 3.12)
src/opening_range/**                     data, signals, engine, validation, report, cli
tests/**                                 one file per module + golden sessions
research/ssrn-7799218.pdf                source paper
research/strategy-opening-range-summary.md  paper-only summary
research/logs/, research/results/        per-run logs and result CSVs
data/cache/                              NQ_M5.parquet etc. (git-ignored)
reports/                                 tables, equity/underwater charts (git-ignored)
```
