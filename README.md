# Crypto bot

Python project for **research backtests**, **Delta Exchange** integration (testnet paper trading first), and an optional **live polling loop** that runs the moving-average strategy against REST APIs.

---

## Design overview

The codebase separates concerns into layers so execution can be swapped without rewriting strategies:

| Layer | Responsibility |
|--------|----------------|
| **Data** | Candle models and CSV loading for offline backtests. |
| **Strategy** | Signal generation (`BUY` / `SELL` / `HOLD`) from price series. |
| **Risk** | Position sizing rules (used by the backtest path today). |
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
    ├── test_delta_exchange.py
    └── test_live_runner.py
```

---

## Major classes and roles

| Symbol | Location | Role |
|--------|-----------|------|
| `Candle` | `data/models.py` | OHLCV bar for backtests. |
| `load_csv` | `data/loader.py` | Builds `[Candle]` from CSV. |
| `Strategy` | `strategy/base.py` | Abstract interface: `generate_signal(index, prices)`. |
| `MovingAverageStrategy` | `strategy/moving_average.py` | MA crossover; configurable short/long windows. |
| `RiskManager` | `risk/risk_manager.py` | `get_position_size(balance, price)` using max fraction of balance. |
| `Order` | `execution/order.py` | Side, price, quantity for simulation / conceptual orders. |
| `Simulator` | `execution/simulator.py` | Cash balance, position, fees; executes `Order` objects in-memory. |
| `BacktestEngine` | `backtest/engine.py` | Iterates prices, asks strategy, sizes via risk, fills via `Simulator`. |
| `calculate_pnl` | `backtest/metrics.py` | Equity from simulator state + last price. |
| `ExecutionClient` | `brokers/base.py` | Protocol for `place_market_order` / `cancel_order`. |
| `DeltaExecutionClient` | `brokers/delta_exchange.py` | Wraps `delta_rest_client`; market orders + cancel. |
| `resolve_perpetual_for_asset` | `brokers/delta_exchange.py` | Maps `btc`/`eth` to venue symbol (e.g. `BTCUSDT` vs `BTCUSD`). |
| `find_perpetual_product_id` | `brokers/delta_exchange.py` | Exact symbol → Delta `product_id`. |
| `EquityExecutionStub` | `brokers/equity_stub.py` | Raises until a real equity broker is added. |

Entry-point scripts are procedural modules (`main`, `paper_trade`, `live_runner`) rather than classes.

---

## Configuration

- Copy **`.env.example`** to **`.env`** locally. Real secrets stay **out of Git** (see `.gitignore`).
- **`DELTA_BASE_URL`** must match where API keys were issued (global vs India; testnet vs production).
- **`live_runner.py`** respects **`ARM_LIVE`**, **`POLL_INTERVAL_SEC`**, **`CANDLE_RESOLUTION`**, **`ORDER_SIZE_CONTRACTS`**, etc. (see `.env.example` comments).

---

## Running

```bash
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
pytest                    # unit tests (no API keys)
python main.py            # CSV backtest
python paper_trade.py --dry-run
ARM_LIVE=0 python live_runner.py --poll-interval 60   # signals only
```

---

## Maintenance

When you make **major** changes (new broker, new runner, strategy interface changes, or large folder moves), update **this README** in the same PR so the structure and class list stay trustworthy.
