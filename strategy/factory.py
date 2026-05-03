from strategy.moving_average import MovingAverageStrategy
from strategy.rsi import RSIStrategy


def build_strategy(
    strategy_name: str,
    *,
    ma_short: int = 5,
    ma_long: int = 20,
    rsi_period: int = 14,
    rsi_oversold: float = 30.0,
    rsi_overbought: float = 70.0,
):
    name = strategy_name.strip().lower()
    if name in ("ma", "moving_average", "moving-average"):
        return MovingAverageStrategy(short_window=ma_short, long_window=ma_long)
    if name == "rsi":
        return RSIStrategy(
            period=rsi_period,
            oversold=rsi_oversold,
            overbought=rsi_overbought,
        )
    raise ValueError(f"Unsupported strategy_name={strategy_name!r}. Use 'ma' or 'rsi'.")
