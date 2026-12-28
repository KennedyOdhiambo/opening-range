# Opening Range — NQ Opening Range Regime Model

Systematic implementation of the Opening Range Regime Model (Albañez 2026):
classify each session by the width of the 9:30–10:00 ET opening range into nine
bands, trade the fixed rule for that band. One contract, flat by 16:00/17:00 ET.

Returns are reported in % of $50,000 capital per contract, $ alongside.

## Pipeline

```
local parquet (data/cache/NQ_M5.parquet, QQQ_M5.parquet)
  -> ET sessions (completeness filter, opening range)
  -> regime R1-R9 (points or percent scale)
  -> rule specs (close / stop / limit / OCO entries, stops, targets, management)
  -> intraday engine (paper intrabar path, per-leg costs)
  -> metrics / holdouts / controls / mirror gate / significance (notebook)
```

Data is downloaded once (authenticated TradingView websocket, token via
`TV_AUTH_TOKEN` env var) into `data/cache/*.parquet`; all runs after that load
the local file only (`load_local_ohlc`). Downloaded windows currently held:
NQ futures 5,352 bars (29 Nov–28 Dec 2026) and QQQ 5,232 bars
(21 Sep–24 Dec 2026) — TV caps intraday history at ~5,000 bars per load.
QQQ is the closest reliably downloadable mimic; the notebook sizes it
notional-matched (`mimic_notional`) so % results are futures-equivalent.

## Run

```bash
uv sync --extra dev
uv run pytest            # 23 tests
uv run jupyter lab       # open notebooks/replicate.ipynb, run all
```

Notebook execution is the intended test path (no CLI).

## Layout

```
config.yaml                  every parameter (paper Table 1 + costs/validation)
src/opening_range/
  config.py                  typed config reader
  data/                      schema, TV websocket scraper, loader/cache, sessions
  signals/                   regimes (width bands), rules (R1-R9 + plain breakout)
  backtest/                  intraday session engine
  validation/                mirror coin test, holdouts, significance (DSR/CI)
  report/                    % metrics, regime/yearly tables, equity plot
tests/                       one file per module, synthetic-bar rule/engine tests
notebooks/replicate.ipynb    end-to-end replication + controls + validation
research/                    paper PDF + paper-only summary
```

Full design, replication targets, and decision register: [plan.md](plan.md).
