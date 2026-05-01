class RiskManager:

    def __init__(self, max_position_size=0.1):
        self.max_position_size = max_position_size

    def get_position_size(self, balance, price):
        return (balance * self.max_position_size) / price
