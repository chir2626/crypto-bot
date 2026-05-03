from abc import ABC, abstractmethod

class Strategy(ABC):
    """
    Strategy interface.

    Input format:
      - index: int, current bar index in the provided candle series
      - candles: list[Candle], ordered oldest -> newest

    Output format:
      - "BUY"  : open/hold long regime
      - "SELL" : open/hold short regime
      - "HOLD" : no directional change
    """

    @abstractmethod
    def generate_signal(self, index, candles):
        pass
