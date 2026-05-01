import pandas as pd
from strategy.base import Strategy

class MovingAverageStrategy(Strategy):

    def __init__(self, short_window=5, long_window=20):
        self.short_window = short_window
        self.long_window = long_window

    def generate_signal(self, index, data):
        if index < self.long_window:
            return "HOLD"

        short_ma = pd.Series(data[:index]).rolling(self.short_window).mean().iloc[-1]
        long_ma = pd.Series(data[:index]).rolling(self.long_window).mean().iloc[-1]

        if short_ma > long_ma:
            return "BUY"
        elif short_ma < long_ma:
            return "SELL"
        return "HOLD"
