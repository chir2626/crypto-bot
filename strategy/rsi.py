import pandas as pd
from strategy.base import Strategy


class RSIStrategy(Strategy):
    """
    RSI Pullback Strategy (Production-Ready)

    Logic:
    - Trend = EMA(50)
    - In uptrend → BUY pullbacks (RSI <= 40)
    - In downtrend → SELL pullbacks (RSI >= 60)

    Features:
    - Signal crossing (no spam)
    - Cooldown to prevent overtrading
    - State tracking
    """

    def __init__(
        self,
        rsi_period=14,
        ema_period=50,
        buy_threshold=40,
        sell_threshold=60,
        cooldown=3
    ):
        self.rsi_period = rsi_period
        self.ema_period = ema_period
        self.buy_threshold = buy_threshold
        self.sell_threshold = sell_threshold
        self.cooldown = cooldown

        self.last_signal = "HOLD"
        self.last_trade_index = -cooldown

    def generate_signal(self, index, candles):
        # Ensure enough data
        if index < max(self.rsi_period, self.ema_period):
            return "HOLD"

        # Cooldown check
        if index - self.last_trade_index < self.cooldown:
            return "HOLD"

        closes = pd.Series([c.close for c in candles[: index + 1]])

        # --- RSI ---
        delta = closes.diff()
        gain = delta.clip(lower=0)
        loss = -delta.clip(upper=0)

        avg_gain = gain.ewm(alpha=1 / self.rsi_period, adjust=False).mean()
        avg_loss = loss.ewm(alpha=1 / self.rsi_period, adjust=False).mean()

        rs = avg_gain / avg_loss.replace(0, 1e-12)
        rsi = 100 - (100 / (1 + rs))

        current_rsi = rsi.iloc[-1]
        prev_rsi = rsi.iloc[-2]

        # --- EMA (trend) ---
        ema = closes.ewm(span=self.ema_period, adjust=False).mean()
        current_price = closes.iloc[-1]
        current_ema = ema.iloc[-1]

        # ======================
        # SIGNAL LOGIC
        # ======================

        # UPTREND → BUY pullback
        if current_price > current_ema:
            if prev_rsi > self.buy_threshold and current_rsi <= self.buy_threshold:
                self.last_signal = "BUY"
                self.last_trade_index = index
                return "BUY"

        # DOWNTREND → SELL pullback
        if current_price < current_ema:
            if prev_rsi < self.sell_threshold and current_rsi >= self.sell_threshold:
                self.last_signal = "SELL"
                self.last_trade_index = index
                return "SELL"

        return "HOLD"