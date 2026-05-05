class Position:
    """
    Tracks an open position with attached SL/TP levels.

    Uses candle high/low for exit checks instead of close — more realistic
    since intra-bar wicks trigger stops on a real exchange.
    """

    def __init__(self, side: str, entry_price: float, size: float, sl: float, tp: float):
        self.side = side
        self.entry_price = entry_price
        self.size = size
        self.sl = sl
        self.tp = tp

    def check_exit(self, candle) -> tuple[str | None, float | None, str | None]:
        """
        Check if this candle triggers SL or TP.

        Returns (exit_side, exit_price, reason) or (None, None, None).
        SL is checked before TP — worst case assumed.
        """
        high = getattr(candle, "high", None)
        low = getattr(candle, "low", None)

        if high is None or low is None:
            close = candle.close
            high = high or close
            low = low or close

        if self.side == "LONG":
            if self.sl and low <= self.sl:
                return "SELL", self.sl, "stop_loss"
            if self.tp and high >= self.tp:
                return "SELL", self.tp, "take_profit"

        elif self.side == "SHORT":
            if self.sl and high >= self.sl:
                return "BUY", self.sl, "stop_loss"
            if self.tp and low <= self.tp:
                return "BUY", self.tp, "take_profit"

        return None, None, None
