# Forward paper-trade protocol

**Status:** initialized 2026-12-29, 0 sessions logged.

- **Instrument:** Dukascopy `USATECH.IDX/USD` (US 100 Tech Index CFD), M5 bid/ask bars.
- **Starting capital:** $10,000.
- **Position:** $2/index point (MNQ-equivalent exposure), fixed size; no compounding changes.
- **Rule scale:** frozen live point bands (paper §3.3). The percent scale remains the historical robustness test, not the live/forward rule.
- **Costs:** trade-level bid/ask fills (long entry ask / exit bid; short entry bid / exit ask) plus Dukascopy volume commission `$45 per $1M` per side, price-scaled. No flat spread charge is added on top of bid/ask fills.
- **Rules:** Table 1 rules in `config.yaml`; snapshot hash in `frozen_rules.json`. R1–R8 trade rules, R6/R9 stand aside. Any change to `session`, `regimes`, `scale`, `backtest`, or `paper_trade` config invalidates the forward record.

## Locking and updates

```bash
# Initializes frozen_rules.json and empty logs (already done once)
.venv/bin/python scripts/forward_paper_log.py --lock

# After new Dukascopy bid/ask bars are added to the local cache
.venv/bin/python scripts/forward_paper_log.py
```

The script refuses to append if rule-bearing config sections differ from the frozen snapshot. It processes only complete sessions on or after `2026-12-29`; historical data before that date is never logged.

## Files

- `frozen_rules.json` — locked config sections and SHA-256.
- `paper_trades.csv` — one row per leg, actual bid/ask execution, spread and commission decomposition, equity after trade.
- `paper_equity.csv` — daily equity path from $10,000.
- `paper_state.json` — last processed session, trade count and state.

## Reporting

Report all logged sessions and trades without filtering losing days or regimes. Primary metrics: net P&L, return, Sharpe, profit factor, max drawdown and trade count. No rule, band, sizing or cost changes are allowed during the forward window; if a change is made, start a new log with a new lock date and keep this one intact.
