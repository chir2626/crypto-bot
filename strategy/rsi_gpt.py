import pandas as pd
from strategy.base import Strategy


class RSIPullbackPro(Strategy):
    """
    RSI Pullback Pro Strategy

    Improvements:
    - Multi-timeframe trend (15m EMA)
    - Strong RSI levels (30/70)
    - Entry confirmation candle
    - Fixed Risk-Reward exits
    """

    def __init__(
        self,
        rsi_period=14,
        ema_period=50,
        buy_threshold=30,
        sell_threshold=70,
        take_profit_pct=0.03,
        stop_loss_pct=0.01,  # 1%
        cooldown=3
    ):
        self.rsi_period = rsi_period
        self.ema_period = ema_period
        self.buy_threshold = buy_threshold
        self.sell_threshold = sell_threshold
        self.rr = take_profit_pct / stop_loss_pct
        self.sl_pct = stop_loss_pct
        self.cooldown = cooldown

        self.last_trade_index = -cooldown

        # Track active trade
        self.position = None  # "LONG" / "SHORT"
        self.entry_price = None
        self.stop_loss = None
        self.take_profit = None

    def _calculate_rsi(self, closes):
        delta = closes.diff()
        gain = delta.clip(lower=0)
        loss = -delta.clip(upper=0)

        avg_gain = gain.ewm(alpha=1 / self.rsi_period, adjust=False).mean()
        avg_loss = loss.ewm(alpha=1 / self.rsi_period, adjust=False).mean()

        rs = avg_gain / avg_loss.replace(0, 1e-12)
        rsi = 100 - (100 / (1 + rs))
        return rsi

    def _calculate_ema(self, closes):
        return closes.ewm(span=self.ema_period, adjust=False).mean()

    def generate_signal(self, index, candles):
        if index < max(self.rsi_period, self.ema_period) + 2:
            return "HOLD"

        # Cooldown
        if index - self.last_trade_index < self.cooldown:
            return "HOLD"

        closes = pd.Series([c.close for c in candles[: index + 1]])
        opens = pd.Series([c.open for c in candles[: index + 1]])

        # === Indicators ===
        rsi = self._calculate_rsi(closes)
        ema = self._calculate_ema(closes)

        current_price = closes.iloc[-1]
        prev_price = closes.iloc[-2]

        current_rsi = rsi.iloc[-1]
        prev_rsi = rsi.iloc[-2]

        # ======================
        # EXIT LOGIC
        # ======================
        if self.position == "LONG":
            if current_price <= self.stop_loss or current_price >= self.take_profit:
                self.position = None
                return "SELL"

        if self.position == "SHORT":
            if current_price >= self.stop_loss or current_price <= self.take_profit:
                self.position = None
                return "BUY"

        # ======================
        # TREND (simulate 15m using smoothing)
        # ======================
        trend_ema = closes.rolling(3).mean()  # approx higher timeframe smoothing

        is_uptrend = prev_price > trend_ema.iloc[-2]
        is_downtrend = prev_price < trend_ema.iloc[-2]

        # ======================
        # ENTRY LOGIC
        # ======================

        # --- LONG SETUP ---
        if self.position is None and is_uptrend:
            # RSI pullback + confirmation
            if prev_rsi < self.buy_threshold and current_rsi > prev_rsi:
                # Confirmation: bullish candle
                if current_price > opens.iloc[-1]:

                    self.position = "LONG"
                    self.entry_price = current_price
                    self.stop_loss = current_price * (1 - self.sl_pct)
                    self.take_profit = current_price * (1 + self.sl_pct * self.rr)

                    self.last_trade_index = index
                    return "BUY"

        # --- SHORT SETUP ---
        if self.position is None and is_downtrend:
            if prev_rsi > self.sell_threshold and current_rsi < prev_rsi:
                # Confirmation: bearish candle
                if current_price < opens.iloc[-1]:

                    self.position = "SHORT"
                    self.entry_price = current_price
                    self.stop_loss = current_price * (1 + self.sl_pct)
                    self.take_profit = current_price * (1 - self.sl_pct * self.rr)

                    self.last_trade_index = index
                    return "SELL"

        return "HOLD"