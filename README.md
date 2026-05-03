# Crypto bot

Python project for **research backtests**, **Delta Exchange** integration (testnet paper trading first), and an optional **live polling loop** that runs a configurable strategy (MA/RSI) against REST APIs.

---

## Design overview

The codebase separates concerns into layers so execution can be swapped without rewriting strategies:

| Layer | Responsibility |
|--------|----------------|
| **Data** | Candle models and CSV loading for offline backtests. |
| **Strategy** | Signal generation (`BUY` / `SELL` / `HOLD`) from price series. |
| **Risk** | `RiskManager` helper (fraction-of-balance sizing); **not** used by `BacktestEngine` — backtest uses the same **edge + `order_contracts`** rules as `live_runner`. |
| **Execution** | Simulated fills (`Simulator`) vs broker adapters under `brokers/`. |
| **Brokers** | Venue-specific clients; Delta is implemented; equities are stubbed for later. |

Live automation (`live_runner.py`) polls Delta for candles, runs the same strategy class as backtests, and optionally submits orders when **`ARM_LIVE=1`**. Orders are sent **only when the signal changes** (edge-triggered), not on every poll while the signal stays the same.

---

## Repository layout

```text
crypto-bot/
├── README.md                 # This file — update when architecture or entry points change materially.
├── requirements.txt
├── .env.example              # Template for Delta URLs and keys (never commit real `.env`).
├── main.py                   # CLI backtest on CSV sample data.
├── paper_trade.py            # One-off Delta testnet/live market order (credentials required).
├── live_runner.py            # Long-running MA loop; REST polling + optional orders.
├── brokers/
│   ├── base.py               # ExecutionClient protocol (future equity/other brokers).
│   ├── delta_exchange.py     # Delta REST adapter + perpetual symbol resolution.
│   └── equity_stub.py        # Placeholder for Indian equity brokers later.
├── strategy/
│   ├── base.py               # Abstract `Strategy`.
│   └── moving_average.py     # Short/long MA crossover strategy.
├── execution/
│   ├── order.py              # Simple `Order` dataclass.
│   └── simulator.py          # Balance, position, fees for backtests / paper simulation.
├── risk/
│   └── risk_manager.py       # Fraction-of-balance sizing (backtest-oriented).
├── data/
│   ├── models.py             # `Candle` dataclass.
│   ├── loader.py             # CSV → list[`Candle`].
│   └── sample.csv            # Tiny example series.
├── backtest/
│   ├── engine.py             # Walk-forward loop: strategy → risk → simulator.
│   └── metrics.py            # PnL / equity helpers.
└── tests/
    ├── test_backtest_engine.py
    ├── test_delta_exchange.py
    ├── test_live_runner.py
    └── test_simulator_costs.py
```

---

## Major classes and roles

| Symbol | Location | Role |
|--------|-----------|------|
| `Candle` | `data/models.py` | OHLCV bar for backtests. |
| `load_csv` | `data/loader.py` | Builds `[Candle]` from CSV. |
| `Strategy` | `strategy/base.py` | Abstract interface: `generate_signal(index, candles)` where candles are full OHLCV objects. |
| `MovingAverageStrategy` | `strategy/moving_average.py` | MA crossover; configurable short/long windows. |
| `RiskManager` | `risk/risk_manager.py` | `get_position_size(balance, price)` using max fraction of balance. |
| `Order` | `execution/order.py` | Side, price, quantity for simulation / conceptual orders. |
| `Simulator` | `execution/simulator.py` | Cash balance, position; models **taker fee**, **half-spread + slippage** vs mid, optional **India TDS** (194S-style) and **GST on fees**. See module docstring; tune rates vs Delta’s fee page / your tax advice. |
| `BacktestEngine` | `backtest/engine.py` | Bar loop: **edge-triggered** trades only (signal changes to `BUY`/`SELL`), **`order_contracts`** sizing — aligned with `live_runner`. |
| `calculate_pnl` | `backtest/metrics.py` | Equity from simulator state + last price. |
| `ExecutionClient` | `brokers/base.py` | Protocol for `place_market_order` / `cancel_order`. |
| `DeltaExecutionClient` | `brokers/delta_exchange.py` | Wraps `delta_rest_client`; market orders + cancel. |
| `resolve_perpetual_for_asset` | `brokers/delta_exchange.py` | Maps `btc`/`eth` to venue symbol (e.g. `BTCUSDT` vs `BTCUSD`). |
| `find_perpetual_product_id` | `brokers/delta_exchange.py` | Exact symbol → Delta `product_id`. |
| `EquityExecutionStub` | `brokers/equity_stub.py` | Raises until a real equity broker is added. |

Entry-point scripts are procedural modules (`main`, `paper_trade`, `live_runner`) rather than classes.

---

## Backtest cost model (`Simulator`)

Backtests use **mid = candle close** as the fair price; fills are **not** guaranteed at mid live.

| Parameter | Purpose |
|-----------|---------|
| `taker_fee_rate` | Exchange taker fee on notional (default **0.05%** — verify on [Delta fees](https://www.delta.exchange/fees/) for your product/tier). |
| `spread_bps` | Full bid–ask width in **basis points**; **half** widens buys and narrows sells vs mid. |
| `slippage_bps` | Extra adverse **bps** stacked with half-spread (market-impact style). |
| `tds_rate` | India **VDA TDS** scenario (**off** by default — set e.g. **`0.01`** to model 194S-style drag). |
| `tds_apply` | **`each_leg`** (conservative drag on buy and sell notional) vs **`sell_only`**. |
| `gst_on_trading_fees_rate` | Optional **GST on the trading-fee rupee amount** (e.g. `0.18`); **not** on full notional. |

**Funding**, borrow, and exact tax law are **not** modeled — adjust parameters manually as scenarios.

Live trading (`paper_trade`, `live_runner`) uses **Delta’s actual fees** on fills; this block applies only to **`Simulator`** / `main.py`.

---

## Configuration

- Copy **`.env.example`** to **`.env`** locally. Real secrets stay **out of Git** (see `.gitignore`).
- **`DELTA_BASE_URL`** must match where API keys were issued (global vs India; testnet vs production).
- **`main.py`** and **`live_runner.py`** share **`ORDER_SIZE_CONTRACTS`**, **`STOP_LOSS_PCT`**, and **`TAKE_PROFIT_PCT`** for comparable sizing/risk.
- Live/paper entry size is **adaptive** by risk: `RISK_PER_TRADE_PCT` × available balance / stop distance, capped by `ORDER_SIZE_CONTRACTS`.
- In **`live_runner.py`**, both BUY and SELL **entry** orders are sent with attached bracket **stop-loss + take-profit** via Delta API; keep both percentages > 0.
- **`live_runner.py`** respects **`ARM_LIVE`**, **`POLL_INTERVAL_SEC`**, **`CANDLE_RESOLUTION`**, etc. (see `.env.example` comments).

---

## Running

```bash
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
pytest                    # unit tests (no API keys)
ORDER_SIZE_CONTRACTS=1 STOP_LOSS_PCT=0.02 TAKE_PROFIT_PCT=0.03 python main.py
python paper_trade.py --dry-run
ARM_LIVE=0 STOP_LOSS_PCT=0.02 TAKE_PROFIT_PCT=0.03 python live_runner.py --poll-interval 60   # signals only
```

Fetch larger historical data from Delta and run deeper backtests:

```bash
python scripts/fetch_history.py --asset btc --resolution 1h --start 2024-01-01 --end 2025-01-01
python main.py --csv data/history/BTCUSD_1h_2024-01-01_2025-01-01.csv
```

Walk-forward tuning (train on one window, test on next window):

```bash
python scripts/walk_forward.py \
  --csv data/history/BTCUSD_1h_2024-01-01_2025-01-01.csv \
  --train-bars 720 --test-bars 168 --step-bars 168
```

---

## Maintenance

When you make **major** changes (new broker, new runner, strategy interface changes, or large folder moves), update **this README** in the same PR so the structure and class list stay trustworthy.
