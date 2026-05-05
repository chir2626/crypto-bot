from strategy.moving_average import MovingAverageStrategy
from strategy.rsi import RSIStrategy
from strategy.rsi_gpt import RSIPullbackPro
from strategy.rsi_mtf import RSIMultiTimeframeStrategy
from strategy.rsi_mtf_pro import RSIMultiTimeframeProStrategy

MULTI_TIMEFRAME_STRATEGIES = {"rsi_mtf", "rsi_mtf_pro"}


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
            cooldown=int(params.get("rsi_cooldown", 3)),
        )
    if name == "rsi_mtf":
        return RSIMultiTimeframeStrategy(
            rsi_period=int(params.get("rsi_period", 14)),
            ema_period=int(params.get("rsi_ema_period", 50)),
            buy_threshold=float(params.get("rsi_buy_threshold", 40)),
            sell_threshold=float(params.get("rsi_sell_threshold", 60)),
        )
    if name == "rsi_mtf_pro":
        return RSIMultiTimeframeProStrategy(
            rsi_period=int(params.get("rsi_period", 14)),
            ema_period=int(params.get("rsi_ema_period", 50)),
            buy_threshold=float(params.get("rsi_buy_threshold", 40)),
            sell_threshold=float(params.get("rsi_sell_threshold", 60)),
            min_volatility=float(params.get("min_volatility", 0.002)),
        )
    raise ValueError(
        f"Unsupported strategy_name={strategy_name!r}. "
        f"Use 'ma', 'rsi', 'rsi_gpt', 'rsi_mtf', or 'rsi_mtf_pro'."
    )
