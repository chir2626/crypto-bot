# Crypto bot

Python project for **research backtests**, **Delta Exchange** integration (testnet paper trading first), and an optional **live polling loop** that runs a configurable strategy (MA / RSI) against REST APIs.

---

## Design overview

The codebase separates concerns into layers so execution can be swapped without rewriting strategies:

| Layer | Responsibility |
|--------|----------------|
| **Data** | Candle models and CSV loading for offline backtests. |
| **Strategy** | Signal generation (`BUY` / `SELL` / `HOLD`) from full OHLCV candle series. Strategies are pluggable — select via `STRATEGY_NAME` in `.env`. |
| **Risk** | `RiskManager` helper (fraction-of-balance sizing); used by `live_runner` for adaptive sizing. |
| **Execution** | Simulated fills (`Simulator`) vs broker adapters under `brokers/`. |
| **Brokers** | Venue-specific clients; Delta is implemented; equities are stubbed for later. |
| **Config** | Centralized env defaults (`config/settings.py`) + strategy params and walk-forward grids (`config/strategies.json`). |

Live automation (`live_runner.py`) polls Delta for candles, runs the same strategy class as backtests, and optionally submits orders when **`ARM_LIVE=1`**. Orders are sent **only when the signal changes** (edge-triggered), not on every poll while the signal stays the same.

---

## Repository layout

```text
crypto-bot/
├── README.md
├── requirements.txt
├── .env.example              # Template for env vars (never commit real `.env`).
├── main.py                   # CLI backtest on CSV data.
├── paper_trade.py            # One-off Delta testnet/live market order.
├── live_runner.py            # Long-running strategy loop; REST polling + optional orders.
├── config/
│   ├── settings.py           # Centralized env defaults + load_strategy_config().
│   └── strategies.json       # Strategy params + walk-forward grid ranges (MA, RSI).
├── strategy/
│   ├── base.py               # Abstract `Strategy` interface (input: candles, output: signal).
│   ├── factory.py            # build_strategy(name, params_dict) — reads from strategies.json.
│   ├── moving_average.py     # Short/long MA crossover strategy.
│   └── rsi.py                # RSI pullback strategy (EMA trend + RSI crossover + cooldown).
├── brokers/
│   ├── base.py               # ExecutionClient protocol.
│   ├── delta_exchange.py     # Delta REST adapter + perpetual symbol resolution.
│   └── equity_stub.py        # Placeholder for Indian equity brokers.
├── execution/
│   ├── order.py              # `Order` dataclass.
│   └── simulator.py          # Balance, position, fees for backtests.
├── risk/
│   └── risk_manager.py       # Risk-based sizing.
├── data/
│   ├── models.py             # `Candle` dataclass (OHLCV).
│   ├── loader.py             # CSV → list[Candle].
│   └── sample.csv            # Tiny example series.
├── backtest/
│   ├── engine.py             # Edge-triggered backtest loop: strategy → simulator.
│   └── metrics.py            # PnL / equity helpers.
├── scripts/
│   ├── fetch_history.py      # Download historical candles from Delta API to CSV.
│   └── walk_forward.py       # Walk-forward parameter tuning (reads grid from strategies.json).
└── tests/
    ├── test_backtest_engine.py
    ├── test_delta_exchange.py
    ├── test_live_runner.py
    ├── test_risk_manager.py
    └── test_simulator_costs.py
```

---

## Strategies

Strategies implement `Strategy.generate_signal(index, candles)` where `candles` is a `list[Candle]` (full OHLCV, oldest → newest). Output is `"BUY"`, `"SELL"`, or `"HOLD"`.

| Strategy | File | Params (in `strategies.json`) |
|----------|------|------|
| **MA crossover** | `strategy/moving_average.py` | `ma_short`, `ma_long` |
| **RSI pullback** | `strategy/rsi.py` | `rsi_period`, `rsi_ema_period`, `rsi_buy_threshold`, `rsi_sell_threshold`, `rsi_cooldown` |

All strategy params and walk-forward grid ranges live in **`config/strategies.json`**. No CLI flags needed for strategy tuning — just edit the JSON file.

To add a new strategy: create a class extending `Strategy`, register it in `strategy/factory.py`, and add a section in `config/strategies.json`.

---

## Major classes and roles

| Symbol | Location | Role |
|--------|-----------|------|
| `Candle` | `data/models.py` | OHLCV bar. |
| `load_csv` | `data/loader.py` | Builds `[Candle]` from CSV. |
| `Strategy` | `strategy/base.py` | Abstract interface: `generate_signal(index, candles)`. |
| `build_strategy` | `strategy/factory.py` | Creates strategy instance from name + params dict. |
| `MovingAverageStrategy` | `strategy/moving_average.py` | MA crossover; configurable short/long windows. |
| `RSIStrategy` | `strategy/rsi.py` | RSI pullback with EMA trend filter, crossover signals, and cooldown. |
| `RiskManager` | `risk/risk_manager.py` | Risk-based position sizing (`get_contract_size_by_risk`). |
| `Order` | `execution/order.py` | Side, price, quantity + metadata (SL/TP, trade_id, reason). |
| `Simulator` | `execution/simulator.py` | Cash balance, position; models taker fee, spread, slippage, optional TDS and GST. |
| `BacktestEngine` | `backtest/engine.py` | Edge-triggered backtest loop with SL/TP exits; auto-caps entry size by balance. |
| `calculate_pnl` | `backtest/metrics.py` | Equity from simulator state + last price. |
| `ExecutionClient` | `brokers/base.py` | Protocol for `place_market_order` / `cancel_order`. |
| `DeltaExecutionClient` | `brokers/delta_exchange.py` | Delta REST adapter; bracket orders with attached SL/TP. |
| `load_strategy_config` | `config/settings.py` | Loads strategy params + grid from `config/strategies.json`. |
| `apply_env_defaults` | `config/settings.py` | Sets missing env vars from centralized defaults. |

---

## Backtest cost model (`Simulator`)

Backtests use **mid = candle close** as the fair price; fills are **not** guaranteed at mid live.

| Parameter | Purpose |
|-----------|---------|
| `taker_fee_rate` | Exchange taker fee on notional (default **0.05%**). |
| `spread_bps` | Full bid–ask width in **bps**; half widens buys and narrows sells vs mid. |
| `slippage_bps` | Extra adverse bps stacked with half-spread. |
| `tds_rate` | India VDA TDS scenario (off by default). |
| `tds_apply` | `each_leg` or `sell_only`. |
| `gst_on_trading_fees_rate` | Optional GST on the trading-fee amount. |

All backtest cost params are configurable via `.env` (see `BACKTEST_*` variables).

---

## Configuration

### `.env` (runtime settings)

Copy **`.env.example`** to **`.env`**. Real secrets stay **out of Git** (`.gitignore`).

Key variables:

| Variable | Purpose |
|----------|---------|
| `DELTA_BASE_URL` | Must match where API keys were issued. |
| `STRATEGY_NAME` | Which strategy to use (`ma` or `rsi`). |
| `ORDER_SIZE_CONTRACTS` | Max contracts cap per entry. |
| `STOP_LOSS_PCT` / `TAKE_PROFIT_PCT` | Attached bracket SL/TP for every entry. |
| `RISK_PER_TRADE_PCT` | Adaptive sizing: fraction of balance risked per trade. |
| `ARM_LIVE` | `1` = place real orders; `0` = log signals only. |
| `BACKTEST_*` | Initial balance, fee rates, spread/slippage for backtests. |

### `config/strategies.json` (strategy params + grid)

All strategy-specific parameters and walk-forward grid ranges live here. Example structure:

```json
{
  "rsi": {
    "params": { "rsi_period": 14, "rsi_ema_period": 50, ... },
    "grid":   { "rsi_period": [10, 14, 18], ... }
  },
  "shared": {
    "params": { "stop_loss_pct": 0.02, ... },
    "grid":   { "sl": [0.01, 0.02, 0.03], ... }
  }
}
```

To tune a strategy: edit `config/strategies.json`, then rerun backtest or walk-forward — no CLI flags needed.

---

## Running

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
pytest                                          # unit tests (no API keys)
```

### Backtest

```bash
python main.py --strategy rsi --csv data/history/BTCUSD_15m_2026-04-01_2026-05-01.csv
python main.py --strategy ma  --csv data/history/BTCUSD_1h_2026-01-01_2026-05-01.csv
python main.py --strategy rsi --show-config      # print effective config before running
```

### Fetch historical data

```bash
python scripts/fetch_history.py --asset btc --resolution 1h --start 2026-01-01 --end 2026-05-01
```

### Walk-forward tuning

```bash
python scripts/walk_forward.py --strategy rsi --csv data/history/BTCUSD_15m_2026-04-01_2026-05-01.csv
python scripts/walk_forward.py --strategy ma  --csv data/history/BTCUSD_1h_2026-01-01_2026-05-01.csv \
  --train-bars 720 --test-bars 168 --step-bars 168
```

### Paper trade (single order)

```bash
python paper_trade.py --dry-run                  # resolve symbol, print params, no order
python paper_trade.py btc --side buy             # place one testnet order
```

### Live loop

```bash
python live_runner.py --strategy rsi             # ARM_LIVE=0: signals only
ARM_LIVE=1 python live_runner.py --strategy rsi  # place real orders on testnet
```

---

## Maintenance

When you make **major** changes (new broker, new strategy, config structure, or large folder moves), update **this README** in the same PR so it stays trustworthy.
