import json
import os
from pathlib import Path

STRATEGIES_JSON = Path(__file__).parent / "strategies.json"


def load_strategy_config(strategy_name: str) -> dict:
    """Load strategy params + grid from config/strategies.json."""
    with open(STRATEGIES_JSON) as f:
        data = json.load(f)
    name = strategy_name.strip().lower()
    if name not in data:
        raise ValueError(
            f"Unknown strategy {strategy_name!r} in {STRATEGIES_JSON}. "
            f"Available: {[k for k in data if k != 'shared']}"
        )
    entry = data[name]
    shared = data.get("shared", {})
    return {
        "params": {**shared.get("params", {}), **entry.get("params", {})},
        "grid": {**shared.get("grid", {}), **entry.get("grid", {})},
    }


ENV_DEFAULTS: dict[str, str] = {
    # Broker/auth
    "DELTA_BASE_URL": "https://testnet-api.delta.exchange",
    "DELTA_API_KEY": "",
    "DELTA_API_SECRET": "",
    # Backtest
    "BACKTEST_CSV": "data/sample.csv",
    "BACKTEST_INITIAL_BALANCE": "100000",
    "BACKTEST_TAKER_FEE_RATE": "0.0005",
    "BACKTEST_SPREAD_BPS": "4.0",
    "BACKTEST_SLIPPAGE_BPS": "2.0",
    "BACKTEST_GST_ON_FEES_RATE": "0.0",
    "BACKTEST_TDS_RATE": "0.0",
    "BACKTEST_TDS_APPLY": "each_leg",
    "BACKTEST_CONTRACT_VALUE": "0.001",
    # Risk sizing (adaptive)
    "RISK_PER_TRADE_PCT": "0.01",
    # Strategy (which one to use; params come from config/strategies.json)
    "STRATEGY_NAME": "ma",
    # Live loop
    "ARM_LIVE": "0",
    "ASSET": "btc",
    "POLL_INTERVAL_SEC": "300",
    "CANDLE_RESOLUTION": "5m",
    "LOOKBACK_BARS": "120",
    # Paper trade
    "PAPER_ASSET": "btc",
    "PAPER_SIDE": "buy",
    "PAPER_ORDER_SIZE": "0",
}


def apply_env_defaults() -> None:
    for key, value in ENV_DEFAULTS.items():
        os.environ.setdefault(key, value)

