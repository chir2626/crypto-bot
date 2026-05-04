import os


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
    # Shared risk/sizing
    "ORDER_SIZE_CONTRACTS": "1",
    "STOP_LOSS_PCT": "0.02",
    "TAKE_PROFIT_PCT": "0.03",
    "RISK_PER_TRADE_PCT": "0.01",
    # Strategy
    "STRATEGY_NAME": "ma",
    "MA_SHORT": "5",
    "MA_LONG": "20",
    "RSI_PERIOD": "14",
    "RSI_EMA_PERIOD": "50",
    "RSI_BUY_THRESHOLD": "40",
    "RSI_SELL_THRESHOLD": "60",
    "RSI_COOLDOWN": "3",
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

