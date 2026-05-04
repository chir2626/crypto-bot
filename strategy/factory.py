from strategy.moving_average import MovingAverageStrategy
from strategy.rsi import RSIStrategy


def build_strategy(
    strategy_name: str,
    *,
    ma_short: int = 5,
    ma_long: int = 20,
    rsi_period: int = 14,
    rsi_ema_period: int = 50,
    rsi_buy_threshold: float = 40.0,
    rsi_sell_threshold: float = 60.0,
    rsi_cooldown: int = 3,
):
    name = strategy_name.strip().lower()
    if name in ("ma", "moving_average", "moving-average"):
        return MovingAverageStrategy(short_window=ma_short, long_window=ma_long)
    if name == "rsi":
        return RSIStrategy(
            rsi_period=rsi_period,
            ema_period=rsi_ema_period,
            buy_threshold=rsi_buy_threshold,
            sell_threshold=rsi_sell_threshold,
            cooldown=rsi_cooldown,
        )
    raise ValueError(f"Unsupported strategy_name={strategy_name!r}. Use 'ma' or 'rsi'.")
