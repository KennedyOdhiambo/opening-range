# Plan — Opening Range Regime Model (ORRM) Implementation & Backtest

> Status: **planning only — do not implement from this file alone.** This doc defines the
> intended project, mirroring the established pattern in `../retest` and `../sfp-reversion`
> where relevant, adapted to this strategy. It is deliberately **corrigible**: every choice
> the paper leaves open is listed as a `[DECISION]` with a proposed default in §11 — correct
> those rows before any code is written. The paper summary lives in
> `research/strategy-opening-range-summary.md`; the paper itself in `research/ssrn-7799218.pdf`.

## 0. Goal and non-goals

**Goal:** replicate the paper's backtest end-to-end on our own data/engine, then subject
the frozen rules to our standard validation gates, and report an honest verdict.

**Non-goals (v1):** live trading, tweaking band edges/rules to improve results, testing
other instruments/sessions as anything but a later transfer check, sizing optimisation.

**Reporting convention (applies everywhere):** headline returns in **% of allocated
capital**. Paper's convention is $50,000 capital per contract — used for replication
targets `[DECISION D7]`. Dollar-per-contract shown alongside, never alone.

## 1. Strategy being implemented (from the paper — frozen rules)

Single input per session: width (points) of the NQ 9:30–10:00 ET opening range.
Nine bands R1–R9 (each includes upper bound), one fixed rule per band:

| Regime | Width | Rule | Stop | Target | Management | Out |
|---|---|---|---|---|---|---|
| R1 | ≤100 | Follow first 15-min close outside (10:15–14:00) | Far side of range | +250pts | BE at +50 | 17:00 |
| R2 | 100–150 | Hour fade: break by 10:45, back inside at 11:00 close → fade | 50 | — | +150 → stop to +50 | 16:00 |
| R3 | 150–175 | Retest: limit at broken edge after first break (by 10:45); no fill by 11:00 → no trade | Far side | +350 | BE at +50 | 17:00 |
| R4 | 175–200 | First touch: stops at both edges from 10:00, OCO, cancel 11:00 | 200 | — | BE at +50 | 17:00 |
| R5 | 200–250 | 11:00 follow only if still outside on break side at 11:00 | 250 | +300 | +150 → stop to +50 | 16:00 |
| R6 | 250–275 | No trade | — | — | — | — |
| R7 | 275–300 | Hour check at next clock-hour close (11:00–14:00): outside → follow, inside → fade, beyond other side → none | Far end of that hourly bar (≥10pts) | +350 | BE at +100 | 16:00 |
| R8 | 300–500 | Fade first break (by 13:00); flip to follow at next hour close if still outside on break side, else keep fade. No 15-min break by 13:00 → follow first hourly close outside (by 15:00) | Fade 350 / follow 150 | 450 both legs | Fade BE at +200; follow +200 → stop to +100 | 16:00 fade / 17:00 follow |
| R9 | >500 | No trade | — | — | — | — |

One contract ($20/pt), one position at a time (R8 legs sequential, each a separate
trade for costs). No indicators, prior-day data, news, or discretion. Holidays and
early-close sessions excluded.

## 2. Project template (adapted from `retest` / `sfp-reversion`)

Both sibling projects use the same skeleton; we reuse it and change only what this
strategy requires:

```
opening-range/
  plan.md                  # this file (planning; later superseded as spec)
  strategy.md              # LATER: exhaustive tradable spec (from paper Table 1)
  README.md                # pipeline, run commands, honest findings/verdict
  config.yaml              # EVERY tunable number — strategy code never hardcodes
  pyproject.toml           # uv, Python 3.12 (see §3)
  .python-version            # 3.12
  .gitignore               # .venv, data/, reports/, caches, notebooks ckpts
  research/
    ssrn-7799218.pdf       # the paper (moved here)
    strategy-opening-range-summary.md  # paper-only summary
    # LATER: sweep/control harnesses, results/, logs/ (one log per run)
  src/opening_range/
    __init__.py
    config.py              # typed config reader (Config.from_file/get/section)
    data/
      schema.py            # canonical OHLC frame (reuse pattern verbatim)
      loader.py            # cache path + fetch dispatch (extend M5, see §4)
      tvws.py              # TradingView websocket scraper (reuse pattern)
      sessions.py          # NEW: session slicing, ET clock, opening-range build
    signals/
      regimes.py           # NEW: width → regime assignment (point & percent scale)
      rules.py             # NEW: R1–R9 order intents (entry/stop/target/mgmt/out)
    backtest/
      engine.py            # NEW intraday session engine (see §6; NOT the FX engine)
    validation/
      random_baseline.py   # mirror-direction coin test (adapted, see §7)
      walk_forward.py      # rolling IS/OOS windows (reuse pattern)
      significance.py      # Sharpe CI + deflated Sharpe (reuse pattern)
      sensitivity.py       # parameter/cost/edge sweeps (reuse pattern)
      holdouts.py          # NEW: paper's era scoring vs pre-set criteria
      controls.py          # NEW: no-split, 3-band, plain breakout (paper §6)
    report/
      metrics_table.py     # % -first metrics (see §7)
      equity_curve.py      # $ and % curves + underwater plot
    cli.py                 # fetch / signals / backtest / validate / compare
  tests/                   # one file per module (see §8)
  data/cache/              # parquet, git-ignored, re-fetchable
  reports/                 # generated, git-ignored
```

Dropped vs siblings: `levels/`, `confirmation/`, `portfolio.py` (single instrument —
overlap/group logic is irrelevant), `philosophy.md` `[DECISION D10]`.

## 3. Tooling (copied pattern, Phase 0)

- Python **3.12**, **uv** (`uv sync --extra dev`), `uv_build` backend, src layout.
- Runtime deps (same as siblings): numpy, pandas, scipy, matplotlib, pyarrow, pyyaml,
  websocket-client. Dev: pytest, ruff (+ jupyterlab/nbstripout only if notebooks wanted).
- CLI entry: `opening-range = "opening_range.cli:main"`.
- Ruff: line-length 100, py312, `E,F,I,UP,B` (ignore E501). Pytest: `testpaths=["tests"]`.

## 4. Data plan — the critical path (do this first, gate everything on it)

Paper data: TradingView `CME_MINI:NQ1!` continuous front-month 5-min bars, not
back-adjusted; from 8 Dec 2011; study 3 Jan 2012–30 Nov 2026; **3,716 complete
sessions** (3,488 through Dec 2025). Session complete ⇔ 5-min bars 10:00–13:00 ET
present **and** closing 5-min bar of every quarter-hour 13:00–16:00 present
(excludes holidays/early closes by construction).

Sibling loader already supports `M5` → TV interval `"5"` and pages newest-first in
5,000-bar chunks, but `fetch_history(max_chunks=12)` caps at ~60k bars — far short of
~14 years of M5 (~340k+ bars). `[DECISION D1]` options:

- **(a) Proposed:** reuse TVWS scraper, fetch in year-sized slices with raised
  `max_chunks`, symbol `CME_MINI:NQ1!` via config `data.tradingview.symbols:
  NQ: [NQ1!, CME_MINI]`; cache `data/cache/NQ_M5.parquet`.
- (b) Alternative vendor for CME NQ futures history if (a) cannot reach 2012.

**Phase-0 gate (must pass before any strategy code):** fetch one early month (e.g.
Jan 2012) and one recent month (e.g. Nov 2026); report sessions found vs paper-era
expectation, bar completeness by the paper's session rule, and duplicate/gap audit
via `schema.validate_ohlc`. Record achievable start date — replication window is
whatever passes completeness, stated honestly, not silently truncated.
`[DECISION D2]` instrument fidelity: `NQ` futures (paper) vs existing `NAS100_USD`
OANDA CFD cache in siblings — default **NQ futures** for replication; NAS100 only as
a later robustness variant, never mixed into headline.

Also needed later (optional, phase-gated): `CBOE:VXN` daily closes (VXN-quartile
check), `CME_MINI:ES1!` (ES transfer check), 1-min bars (fill-path check).

Timezone handling `[DECISION D3]`: store UTC (schema), convert to **America/New_York**
for all session logic (9:30/10:00/11:00/hour closes, DST by ET date). Session date =
ET date of the 9:30 open. Globex overnight bars before 9:30 are ignored (paper uses
cash session only); rolls: none needed (continuous series, flat intraday) — but the
front-month rollover days' bars are whatever `NQ1!` prints, as in the paper.

## 5. Signals plan

`sessions.py`: slice each ET session (09:30–17:00), build the opening range
(high/low 09:30–10:00 from 5-min bars), 15-min closes (10:15…), hourly closes
(11:00…16:00), and the paper's completeness filter. Bar aggregation from 5-min:
15-min bars aligned to ET clock quarters; the 16:00–17:00 hour stays hourly
(matching paper engine stepping: 5-min to 12:55, 15-min 13:00–15:45, hourly 16–17).

`regimes.py`: width → R1–R9 on two scales `[DECISION D4]`:
- `points`: bands as frozen (pts).
- `percent`: rescale session prices by *k* = 22,000/9:30-open, apply point bands,
  divide P&L by *k*. Headline replication uses percent; point bands reported for
  2024–25 and 2026, and for live.

`rules.py`: one function per regime emitting order intent(s) — entry type
(close / stop / limit), entry trigger time window, direction, stop price/dist,
target, management triggers (breakeven, lock-profit), time-out, and for R8 the
second-leg flip logic. All numbers from `config.yaml` (`regimes:` section mirroring
paper Table 1). No signal may use data after its trigger bar; regime known only
at 10:00 ET.

## 6. Backtest engine plan (new semantics — do not reuse the FX engine as-is)

Sibling engine (next-bar market fills, limit expiry, pip costs, 1%-risk sizing) is
the wrong shape. New session engine, same code pattern (params dataclass
`from_config`, `BacktestResult(trades_df, equity_curve)`):

- **Fills:** close-based entries fill **at the signal close** (paper); stop/limit/
  target/protective orders fill at their price when touched. Within-bar path when
  both stop and target are inside one bar: prior close → nearer extreme → far
  extreme → close (paper assumption — make it a config flag so a 1-min/next-bar
  variant can be run later `[DECISION D5]`).
- **Orders:** OCO for R4; R3 limit expiry 11:00; R8 sequential legs (fade, then
  optional flip) each logged/costed as a trade.
- **Management:** breakeven and lock-profit stop moves trigger on touched price;
  time exits 16:00/17:00 ET intraday (not overnight/session rules from siblings).
- **Costs (config, paper arithmetic):** fees $15/trade; slippage scenarios
  `fees_only | flat50 | price_scaled` where price-scaled =
  max($10, $50×open/22,000) per trade. Headline stress = flat $50. Also report
  per-era points-of-slippage absorbed (paper Table 12).
- **Sizing `[DECISION D6]`:** 1 contract flat ($20/pt → $ P&L), reported as % of
  $50k capital/contract. The siblings' 1%-risk sizing is **not** used for headline;
  any account-% variant is a separate, clearly labelled run.
- **Trades schema:** paper-aligned columns — session date, regime, leg, direction,
  entry/exit ts+price, exit_reason (stop/target/time/breakeven/lock), gross $,
  costs $, net $, points. Equity on **closed daily** $ P&L (paper drawdown basis),
  plus % of capital series.

## 7. Validation & reporting plan (paper tests first, sibling gates adapted)

Run in this order; every test pre-specified in writing before it is run (sibling habit):

1. **Headline replication (percent scale, 2012–2025):** sessions 3,488; trades 2,149;
   after fees +487.7% of $50k capital (Sharpe 1.06, max DD −54.8%); after $50 slip
   +272.8% (Sharpe 0.59, max DD −116.1%); price-scaled slip +393.8%. Tolerance
   `[DECISION D8]`: exact session/trade counts if same data+engine; P&L within a
   stated % band, discrepancies itemised (data vendor/fill differences).
2. **Holdout scoring (paper §5 criteria):** PASS = profitable after slippage &
   PF-slip ≥1.2; WEAK PASS = fees-only profitable; FAIL = fees-unprofitable.
   Windows: 2012–14, 2015–20, pooled 2012–20, seen-not-fitted 2021–23, fitting 2024–25.
   Targets: H2 FAIL (fees −6.8% cum. of $50k), H1 WEAK PASS, pooled slip −68.7% cum.
3. **Controls (same engine/sessions/costs):** no-split (R1 rule daily), 3-band,
   plain 30-min breakout, random-direction mirror, buy-and-hold (roll-adjusted
   per paper §6.2). Targets after slip: no-split −76.0% cum., 3-band ≈−1.1% cum.,
   9-band +272.8% cum. (all % of $50k).
4. **Random/mirror baseline gate (always first in `backtest` CLI):** mirror each
   trade (same entry/stop/target/time, opposite side), 2,000 draws fixed seed;
   model must beat the draw distribution (paper: 0/2,000 match full-period after fees).
   Plus sibling-style random-entry sanity that the engine itself is honest.
5. **Walk-forward:** sibling rolling IS→OOS on the percent-scale series for any
   tuning claim, **plus** paper's walk-forward rule assignment (§7) as a named
   experiment (bands fixed; yearly pick per-band best-of-8 on prior 2 years).
6. **Significance:** daily Sharpe CI, PSR/DSR with an explicit effective-trials
   assumption (paper: survives DSR≥0.95 after fees only if trials ≲89; after
   slippage ≲2 — report both, don't cherry-pick). Trade-count and regime-count
   caveats stated.
7. **Sensitivity:** band edges ±10/±25 pts together (retain-% of headline slip
   profit); cost scenarios; point vs percent by era; single-edge shifts only if
   time permits (paper lists as not run).
8. **Diagnostics:** per-regime and per-year/month tables; exit-reason split;
   trade distribution (median ≈ −0.03% of $50k, best-5% share); concentration
   (ex-top-20 sessions); Monte Carlo reshuffle drawdown odds; VXN quartiles and
   ES transfer as **phase-2 optional** experiments.
9. **PBO** (8⁹ assignments, CSCV): phase-2 optional; bands-fixed limitation stated.

Reports: metrics table (% first), equity curve ($ + % of capital), underwater
(drawdown %) chart, per-era/regime/year tables as CSV under `reports/` (git-ignored).
README ends with an honest verdict section like siblings' ("no edge survives OOS"
style) — in-sample green adopts nothing.

## 8. Tests plan (one file per module, sibling style)

`test_schema`, `test_loader` (symbol mapping `CME_MINI:NQ1!`, M5 interval, cache),
`test_sessions` (ET/DST session slicing, completeness rule, opening-range build,
15-min/hourly close alignment), `test_regimes` (boundary inclusivity: 100.00=R1,
100.25=R2; percent-scale *k* maths), `test_rules` (each R1–R9 on synthetic bars:
triggers, windows, no-trade cases, R8 flip/no-flip), `test_backtest` (intrabar
path stop-vs-target ordering, BE/lock moves, time exits, OCO cancel, R3 limit
expiry/fill-on-touch, R8 two legs + costs per leg, fees/slip scenarios,
percent-scale P&L÷*k*), `test_random_baseline` (mirror construction, seed stability),
`test_validation` (holdout criteria, WF windows, Sharpe CI/DSR on known series),
`test_report` (% conversions), `test_cli` (fetch/signals/backtest/validate/compare
smoke on synthetic data), `test_config` (every paper Table-1 number present).
Golden checks: paper Fig. 4 example sessions (e.g. R8 10 Jun 2026 target trade
+$8,985 after fees) reproduced bar-for-bar once data is available.

## 9. CLI plan (sibling verbs, adapted)

```
uv run opening-range fetch NQ --granularity M5 --start 2012-01-01   # paging by year slices
uv run opening-range signals NQ --start ... --end ... --out signals.csv
uv run opening-range backtest NQ --scale percent --cost flat50     # + mirror gate + plots
uv run opening-range validate NQ                                   # holdouts + WF + significance
uv run opening-range validate NQ --parameter band_shift --values -25 -10 10 25
uv run opening-range compare                                       # controls + rivals, era table
```

`portfolio` command from siblings is dropped (single instrument) `[DECISION D9]`;
`compare` replaces it.

## 10. Phases & exit gates

| Phase | Work | Exit gate |
|---|---|---|
| 0 Scaffold | uv/pyproject/config skeleton, git, tests harness | `uv sync` + empty suite green |
| 1 Data spike | TVWS M5 paging for `CME_MINI:NQ1!`, completeness audit | Session counts match paper by era (± stated tolerance) |
| 2 Sessions+rules | §5 modules + tests | Synthetic-bar tests per regime pass; boundaries exact |
| 3 Engine | §6 session engine + costs | Fig.4/5 golden sessions reproduce; mirror gate runs |
| 4 Replication | Percent-scale headline 2012–25; point bands 2024–26 | Counts/P&L vs paper targets itemised (§7.1) |
| 5 Controls+holdouts | §7.2–7.3 scoring | Era table complete **including losing windows** |
| 6 Validation | Mirror, WF, significance/DSR, edge-shift & cost sensitivity | Verdict written from OOS only |
| 7 (optional) | WF rule assignment, PBO, ES, VXN, 1-min rerun | Each pre-specified before running |
| 8 Report | README findings + reports/ artefacts | Honest verdict; no in-sample-only claims |

## 11. Corrigible register — correct these before coding

| ID | Decision | Proposed default | Alternatives |
|---|---|---|---|
| D1 | NQ futures data source/depth | TVWS `CME_MINI:NQ1!` M5, year-sliced paging | Other CME vendor; shorter window (state honestly) |
| D2 | Instrument fidelity | NQ futures (`NQ1!`) | `NAS100_USD` CFD (siblings' cache) |
| D3 | Session/timezone | ET (America/New_York) cash session 09:30–17:00, UTC storage | UTC-hour rules (siblings) — rejected: paper is ET-clock |
| D4 | Scales | Percent headline; points 2024–25/2026/live | Points only |
| D5 | Intrabar fills | Paper path (close→near→far→close), close fills at close, limits on touch | Next-bar fills; 1-min rerun (phase 2) |
| D6 | Sizing | 1 contract, $20/pt | 1%-risk account sizing (separate labelled run only) |
| D7 | % denominator | $50,000/contract (paper convention), labelled | Live account equity % |
| D8 | Replication tolerance | Exact counts on same data; P&L deltas itemised | Loose tolerance (state number) |
| D9 | CLI surface | fetch/signals/backtest/validate/compare | Keep sibling `portfolio` verb |
| D10 | Docs set | plan.md now → strategy.md (spec) + README later; no philosophy.md | Add philosophy.md (paper §8 mechanisms) |

Paper ambiguities to resolve in code docs (not silently): R7 stop = "far end of that
hourly bar" (which bar/stop side — Table 1 wording); R8 no-break-by-13:00 fallback
(hourly-close entry details); R3 limit fill-on-touch flattery (unmeasured in paper);
effective-trials count for DSR (paper: unmeasured).
