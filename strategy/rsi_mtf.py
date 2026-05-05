import pandas as pd
from strategy.base import Strategy


class RSIMultiTimeframeStrategy(Strategy):
    """
    Multi-timeframe RSI strategy

    - 15m → trend (EMA)
    - 5m  → entry (RSI)
    """

    def __init__(
        self,
        rsi_period=14,
        ema_period=50,
        buy_threshold=40,
        sell_threshold=60,
    ):
        self.rsi_period = rsi_period
        self.ema_period = ema_period
        self.buy_threshold = buy_threshold
        self.sell_threshold = sell_threshold

    def _rsi(self, closes):
        delta = closes.diff()
        gain = delta.clip(lower=0)
        loss = -delta.clip(upper=0)

        avg_gain = gain.ewm(alpha=1 / self.rsi_period).mean()
        avg_loss = loss.ewm(alpha=1 / self.rsi_period).mean()

        rs = avg_gain / avg_loss.replace(0, 1e-12)
        return 100 - (100 / (1 + rs))

    def _ema(self, closes):
        return closes.ewm(span=self.ema_period).mean()

    def generate_signal(self, index, candles_5m, candles_15m):
        if index < self.rsi_period + 2:
            return "HOLD"

        # -----------------------
        # 5m RSI (entry)
        # -----------------------
        closes_5m = pd.Series([c.close for c in candles_5m[: index + 1]])
        rsi = self._rsi(closes_5m)

        current_rsi = rsi.iloc[-1]
        prev_rsi = rsi.iloc[-2]

        # -----------------------
        # 15m EMA (trend)
        # -----------------------
        closes_15m = pd.Series([c.close for c in candles_15m])

        ema = self._ema(closes_15m)

        current_price_15m = closes_15m.iloc[-1]
        current_ema = ema.iloc[-1]

        uptrend = current_price_15m > current_ema
        downtrend = current_price_15m < current_ema

        # -----------------------
        # SIGNALS
        # -----------------------
        if uptrend:
            if prev_rsi < self.buy_threshold and current_rsi > prev_rsi:
                return "BUY"

        if downtrend:
            if prev_rsi > self.sell_threshold and current_rsi < prev_rsi:
                return "SELL"

        return "HOLD"