import pandas as pd
from data.models import Candle

def load_csv(path: str):
    df = pd.read_csv(path)

    candles = []
    for _, row in df.iterrows():
        candles.append(Candle(
            timestamp=row["timestamp"],
            open=row["open"],
            high=row["high"],
            low=row["low"],
            close=row["close"],
            volume=row["volume"]
        ))
    return candles
