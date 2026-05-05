class Position:
    def __init__(self, side, entry_price, size, sl, tp):
        self.side = side
        self.entry_price = entry_price
        self.size = size
        self.sl = sl
        self.tp = tp
        self.is_open = True

    def check_exit(self, price):
        if not self.is_open:
            return None

        if self.side == "LONG":
            if price <= self.sl or price >= self.tp:
                self.is_open = False
                return "SELL"

        if self.side == "SHORT":
            if price >= self.sl or price <= self.tp:
                self.is_open = False
                return "BUY"

        return None