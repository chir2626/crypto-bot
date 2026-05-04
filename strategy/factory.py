from strategy.moving_average import MovingAverageStrategy
from strategy.rsi import RSIStrategy
from strategy.rsi_gpt import RSIPullbackPro


def build_strategy(strategy_name: str, params: dict):
    """
    Build a strategy instance from its name and a params dict.

    Params come from config/strategies.json (loaded via load_strategy_config).
    """
    name = strategy_name.strip().lower()
    if name in ("ma", "moving_average", "moving-average"):
        return MovingAverageStrategy(
            short_window=int(params.get("ma_short", 5)),
            long_window=int(params.get("ma_long", 20)),
        )
    if name == "rsi":
        return RSIStrategy(
            rsi_period=int(params.get("rsi_period", 14)),
            ema_period=int(params.get("rsi_ema_period", 50)),
            buy_threshold=float(params.get("rsi_buy_threshold", 45)),
            sell_threshold=float(params.get("rsi_sell_threshold", 55)),
            cooldown=int(params.get("rsi_cooldown", 1)),
        )
    if name == "rsi_gpt":
        return RSIPullbackPro(
            rsi_period=int(params.get("rsi_period", 14)),
            ema_period=int(params.get("rsi_ema_period", 50)),
            buy_threshold=float(params.get("rsi_buy_threshold", 30)),
            sell_threshold=float(params.get("rsi_sell_threshold", 70)),
            stop_loss_pct=float(params.get("stop_loss_pct", 0.01)),
            take_profit_pct=float(params.get("take_profit_pct", 0.03)),
            cooldown=int(params.get("rsi_cooldown", 3)),
        )
    raise ValueError(f"Unsupported strategy_name={strategy_name!r}. Use 'ma', 'rsi', or 'rsi_gpt'.")
