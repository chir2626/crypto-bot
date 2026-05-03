import pandas as pd

from strategy.base import Strategy


class RSIStrategy(Strategy):
    """
    Simple RSI threshold strategy.

    - BUY when RSI <= oversold
    - SELL when RSI >= overbought
    - HOLD otherwise
    """

    def __init__(self, period: int = 14, oversold: float = 30.0, overbought: float = 70.0):
        self.period = int(period)
        self.oversold = float(oversold)
        self.overbought = float(overbought)

    def generate_signal(self, index, candles):
        if index <= self.period:
            return "HOLD"

        closes = pd.Series([c.close for c in candles[: index + 1]])
        delta = closes.diff()
        gain = delta.clip(lower=0)
        loss = -delta.clip(upper=0)

        # Wilder-style smoothing approximation using EMA(alpha=1/period)
        avg_gain = gain.ewm(alpha=1 / self.period, adjust=False).mean()
        avg_loss = loss.ewm(alpha=1 / self.period, adjust=False).mean()
        rs = avg_gain / avg_loss.replace(0, 1e-12)
        rsi = 100 - (100 / (1 + rs))
        last_rsi = float(rsi.iloc[-1])

        if last_rsi <= self.oversold:
            return "BUY"
        if last_rsi >= self.overbought:
            return "SELL"
        return "HOLD"
