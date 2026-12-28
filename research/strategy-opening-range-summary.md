# Opening Range Regime Model (ORRM) — Summary of Albañez (2026)

Source: `ssrn-7799218.pdf` — "The Opening Range Regime Model: Trading Nasdaq-100 futures
by the width of the first thirty minutes", Manolo Albañez, Albañez Research WP No. 1, Dec 2026.
Backtest through 30 Nov 2026; rules frozen 1 Dec 2026; live test from 1 Dec 2026.

Summary of the paper only. Items the paper does not specify / tests not run are in §9.

## 1. Thesis in one line

Classify each NQ session by the width (points) of the 9:30–10:00 ET opening range into
one of nine bands (R1–R9), and apply that band's fixed trade rule (follow / fade /
retest / first-touch / wait / stand aside) — one contract, one position at a time,
flat by 16:00 or 17:00 ET, no other inputs.

## 2. Rules (frozen 1 Dec 2026; $20/point, 1 NQ)

| Regime | Width (pts) | Sessions '12–25 | Rule | Stop | Target | Management | Out |
|---|---|---|---|---|---|---|---|
| R1 | ≤100 | 41% | Follow first 15-min close outside range (closes 10:15–14:00), enter at close in break direction | Far side of range | +250 ($5,000) | Breakeven at +50 | 17:00 |
| R2 | 100–150 | 31% | Hour fade: if first break (by 10:45) is back inside at 11:00 close, fade at that close; else no trade | 50 ($1,000) | None | At +150, stop to +50 | 16:00 |
| R3 | 150–175 | 8.8% | Retest follow: limit at broken edge in break direction after first break (by 10:45); no fill by 11:00 → no trade | Far side of range | +350 ($7,000) | Breakeven at +50 | 17:00 |
| R4 | 175–200 | 5.9% | First touch: buy/sell stops at both edges from 10:00, OCO; cancel 11:00 if unfilled | 200 ($4,000) | None | Breakeven at +50 | 17:00 |
| R5 | 200–250 | 7.0% | 11:00 follow: enter at 11:00 close only if still outside on break side | 250 ($5,000) | +300 ($6,000) | At +150, stop to +50 | 16:00 |
| R6 | 250–275 | 1.9% | No trade | — | — | — | — |
| R7 | 275–300 | 1.5% | Hour check: at next clock-hour close (11:00–14:00), outside → follow, inside → fade, beyond other side → no trade | Far end of that hourly bar (min 10pts) | +350 ($7,000) | Breakeven at +100 | 16:00 |
| R8 | 300–500 | 2.8% | Fade first break (by 13:00); at next hour close, if still outside on break side flip to follow, else keep fade. No break by 13:00 → follow first hourly close outside (by 15:00) | Fade 350 / follow 150 | 450 ($9,000), both legs | Fade: BE at +200. Follow: at +200 stop to +100 | 16:00 fade / 17:00 follow |
| R9 | >500 | 0.6% | No trade | — | — | — | — |

Each band includes its upper bound (100.00 = R1). R8 legs are sequential; each counts
(and pays costs) as a separate trade. Holidays/early closes excluded.

## 3. Data, engine, scales, costs

- TradingView `CME_MINI:NQ1!` continuous front-month, 5-min bars (from 8 Dec 2011),
  not back-adjusted (all trades close same day). Study from 3 Jan 2012; 3,716 complete
  sessions to 30 Nov 2026 (3,488 to Dec 2025). Session requires bars 10:00–13:00 and
  quarter-hour closing bars 13:00–16:00 present.
- Engine (TradingView Deep Backtesting, one Pine Script): 5-min bars 10:00–12:55,
  15-min 13:00–15:45, hourly 16:00–17:00. Intrabar path assumed: prior close → nearer
  extreme → far extreme → close. Close entries fill at close; stop/limit/target/
  protective fills at touched price. Reproduces dev backtest within 0.8%.
- **Percent scale (historical tests):** each session's prices × *k*=22,000/9:30-open,
  point rules applied, P&L ÷ *k* — bands become fixed % of price (100pts = 0.45% at
  NQ=22,000). Live trading uses point bands.
- **Costs:** $15/trade round trip ("after fees"); headline stress adds **$50/trade**
  ("after slippage"); also price-scaled line max($10, $50×open/22,000). Sharpe = mean/
  s.d. of daily $ P&L over all sessions ×√252, no cash deduction.
- Rules designed mainly Jan 2024–Nov 2026 (2021–23 viewed for some rules; 2018–21 for
  R9 stand-aside decision); frozen 1 Dec 2026. Tests pre-specified 4 Dec 2026; audit 5 Dec.

## 4. Headline results (percent scale, 1 NQ)

| Window | Trades | After fees | After $50 slip | PF (fees/slip) | Win% | Sharpe (fees/slip) | Max DD (fees/slip) |
|---|---|---|---|---|---|---|---|
| **2012–2025** | 2,149 | **+$243,856** | **+$136,406** | 1.39 / 1.19 | 34% | 1.06 / 0.59 | −$27,403 / −$58,043 |
| Holdouts 2012–2020 | 1,407 | +$36,001 | −$34,349 | 1.15 / 0.88 | 34% | 0.48 / −0.46 | −$12,408 / −$58,043 |
| 2021–2025 | 742 | +$207,855 | +$170,755 | 1.54 / 1.42 | 36% | 1.66 / 1.37 | −$27,403 / −$30,053 |
| 2024–25 (point bands) | 313 | +$126,065 | +$110,415 | 1.65 / 1.54 | 39% | 2.02 / 1.77 | −$19,040 / −$20,140 |

Avg trade after fees $113 (avg win +$1,181 / avg loss −$450); 1,149 long / 1,000 short;
daily t=3.95 after fees. Price-scaled slippage 2012–25: +$196,901. 72% of after-slippage
total comes from 2024–25 (fitting window); 2012–2023 alone +$38,529 after slippage (t=0.88).
After fees profitable 9/14 years, after $50 slippage 6/14; profit concentrated 2020–22, 2024–25;
2023 the only recent losing year (−$4,153 after fees). 2026 (in fitting window): percent scale
+$44,341 fees/113 trades; point bands +$120,895 fees/143 trades, Sharpe 3.21.

Per $50,000 capital/contract (paper's reporting convention, after slippage): 2012–14 −18%/yr,
worst DD within era 53% of capital; 2015–20 −3%/yr, 63%; 2021–23 +49%/yr, 38%;
2024–25 percent +98%/yr, 60% (point +110%/yr, 40%).

Trade distribution: median −$15, mean +$113 (after fees); best 5% of trades = 184% of net,
remaining 95% net negative; largest gain +$20,475, largest loss −$4,695. Exits: time exits
832 trades +$453,590; targets 95 trades +$285,348; stops 606 trades −$518,671;
breakeven/lock 616 trades +$23,589 (after fees).

## 5. By regime (percent scale, 2012–25, after fees / after $50 slip)

R1: 1,330 trades, +$76,446 / +$9,946, PF 1.26, avg +$57, t=2.36.
R2: 208 trades, +$31,141 / +$20,741, PF 1.49, avg +$150, t=1.20.
R3: 128 trades, +$32,430 / +$26,030, PF 2.20, avg +$253, t=2.11.
R4: 186 trades, +$39,016 / +$29,716, PF 1.59, avg +$210, t=1.61.
R5: 106 trades, +$16,846 / +$11,546, PF 1.24, avg +$159, t=0.81.
R7: 50 trades, −$2,640 / −$5,140, PF 0.90, avg −$53, t=−0.26.
R8: 141 trades (legs), +$50,617 / +$43,567, PF 1.60, avg +$359, t=1.92.
R6/R9: no trades. Holdout profits came mainly from R4 (+$23,122 fees, 79 trades, t=2.08)
and R8 (+$20,597, 49 trades, t=1.82); all other regimes together −$7,718 in holdout years.
Per-regime samples are small; the paper evaluates the portfolio, not individual bands.

## 6. Holdouts (pre-specified criteria: PASS = profitable after slippage & PFslip ≥1.2;
WEAK PASS = profitable after fees only; FAIL = unprofitable after fees)

- **Holdout 2 (Jan 2012–Dec 2014): FAIL** — fees −$3,417, slip −$26,617, PF 0.93/0.58, Sharpe −0.34, coin p=0.306.
- **Holdout 1 (Jan 2015–Dec 2020): WEAK PASS** — fees +$39,418, slip −$7,732, PF 1.20/0.97, Sharpe 0.67, coin p=0.021.
- Pooled holdouts: fees +$36,001 (t=1.44), slip −$34,349; under price-scaled slippage +$17,187.
- Direction beats random (coin test) in 2015–20 (p=0.021), 2021–23 (p=0.001), 2024–25 (p=0.002),
  full period (0 of 2,000 draws match model); not in 2012–14 (p=0.306) or 2026 (p=0.202).

## 7. Comparisons and controls (same engine/sessions/costs, 2012–25, after fees + $50 slip)

ORRM +$136,406 (2,149 trades) ranks first of 7 trading rules, ahead of plain 30-min breakout
+$54,105 (fees +$221,605, Sharpe 0.57, max DD −$87,580), Marx-style +$17,440, Zarattini-Aziz
−$23,980, trend-filtered breakout −$50,015, Gao intraday momentum −$268,855.
Buy-and-hold (1 NQ, roll-adjusted, no costs): +$407,940, Sharpe 0.60, max DD −$124,555.
Model wins **0 of 5 eras** outright (buy-and-hold included); vs trading rules alone it is
1st in 2012–14 and 2015–20, 2nd in the other three eras, 1st full-period. Daily correlation
with buy-and-hold = −0.13; 50/50 mix (after fees): +$325,898, Sharpe 0.95, max DD −$60,911.

**Width-split controls:** no split (R1 rule every session) +$123,226 fees / **−$37,974 slip**;
3 bands (≤150 R1 rule, 150–300 R3, >300 R8) +$141,011 fees / **−$539 slip** (price-scaled
+$78,759); 9 bands +$136,406 slip. Paper's pre-set reading: "finer bands matter" (3-band
retains <50% of 9-band profit), with overfitting flag raised.

## 8. Robustness, overfitting tests, regime/volatility patterns

- **Walk-forward assignment:** with 9 bands fixed, each year 2014–25 pick per band the rule
  (of 7 rules or no-trade) best after-fee over prior 2 years. Result after slip 2014–25:
  **+$188,132** (2,494 trades) vs frozen +$157,709, 3-band +$25,292, no-split −$8,931.
  Matched frozen assignment in only 16/108 band-years; trailed frozen in 2014–20 (−$21,404 vs −$13,046).
  Limitation stated: rules/bands themselves were designed on 2024–26.
- **PBO** (8⁹≈134M assignments, 16 blocks, 12,870 splits): 0.03 after fees, 0.13 after
  slippage (low by pre-set <0.20 threshold); bands held fixed.
- **Band-edge shifts** (all edges ±10/±25pts): retains 85%/98%/80%/34% of after-slip profit
  respectively; none loses money full-period. Pre-set verdict: "in between".
- **Monte Carlo reshuffles** (10,000): after-fees actual max DD −$27,403 is typical
  (33% of shuffles worse; median −$24,586); deeper than $40k in 3.4%, $60k in 0.04%.
- **Concentration:** top-10 sessions = 35% of after-fee net; excluding top-20 sessions still
  +$105,019 after fees but −$1,281 after slippage (2024–25 alone turns negative ex-top-20).
- **Cost tolerance:** avg trade after fees absorbs 5.7pts slippage/round-trip full period
  (2012–20: ≤2.1pts; 2021+: ≥10.9pts). **Multiple testing (DSR):** after slippage the
  2012–25 result holds DSR≥0.95 only up to ≈2 effective trials; after fees up to ≈89
  (fitting window ≈130 fees / ≈45 slip). Effective trial count not measured.
- **Same rules on ES (S&P 500, percent scale):** +$21,118 after fees (2,648 trades, PF 1.04,
  Sharpe 0.15, max DD −$29,460) but **−$111,282 after $50 slippage** — "weak pass".
- **Width mechanism checks:** opening width vs rest-of-session range Spearman 0.60 (3,487
  sessions); median rest-of-session range 0.75% of price (R1) → 2.48% (R8). By prior-day
  VXN quartile (after fees): Q1 calmest (≤16.1) −$4,287, Sharpe −0.22; Q3 +$118,864,
  Sharpe 1.84; Q4 +$89,105, Sharpe 1.07. Paper notes 96% of Q1 sessions are pre-2020.

## 9. Live protocol, falsification criteria, limitations (paper §§9–10)

Live test from 1 Dec 2026 (point bands, 1 NQ, same engine/costs; fills are not broker fills).
Monthly review scores model plus no-split, 3-band and plain-breakout controls on same
sessions; each regime has pre-set alarm levels (watch / stop-and-review / broken — Table 20).
Model is treated as **failed, not re-tuned**, if any occurs: (1) live DD after fees >$40,000
within first 12 months; (2) live annualised Sharpe after fees ≤0 after 24 months;
(3) random-direction p>0.20 over first 250 live trades; (4) no-split or 3-band control beats
model after slippage over first 24 live months; (5) ≥2 regimes reach "broken" level.
Price trigger: if NQ opens above 35,000, re-score percent vs point bands before any change;
any rule change restarts the out-of-sample clock and is never pooled with prior results.

Limitations stated by the paper: fitted on short, favourable Jan 2024–Nov 2026 window after
>20 other ideas tested; edge requires fine (9) bands; holdouts weak (2012–20 lost after
slippage, calmest VXN quartile lost); point bands calibrated near NQ=22,000 (2026 avg open
27,927); dollar totals dominated by recent high-price years; 5-min bars with assumed intrabar
path, close fills at close, limits fill on touch (R3 flattery unmeasured), no queue modelling;
thin per-regime samples; rivals rebuilt from public descriptions; NQ/US-open only (ES fails
after slippage); no live record yet. Tests not run are listed in §9 (e.g. 1-min next-bar rerun,
single-edge shifts, block bootstrap on 2012–23). Code/data: TradingView data not redistributed;
Pine engine/decoders/scripts held privately, available from author on request.

## 10. Not specified in the paper

| Item | Paper |
|---|---|
| Position sizing live | Backtests are 1 contract; per-$50,000 figures are a reporting convention, "not a sizing recommendation" (§10.1). |
| Broker fills/queue | Live protocol tests rules, not execution; fills are not broker fills; R3 touch-fill effect unmeasured (§§7.6, 9). |
| Live results | Table 21 intentionally blank at issuance; first completion at Jan 2027 monthly review (§10.5). |
