from dataclasses import dataclass
from typing import Optional

@dataclass
class Order:
    side: str
    price: float
    quantity: float
    timestamp: Optional[int] = None
    reason: Optional[str] = None
    trade_id: Optional[int] = None
    stop_price: Optional[float] = None
    take_profit_price: Optional[float] = None
    close_reason: Optional[str] = None
