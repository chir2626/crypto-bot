class Simulator:

    def __init__(self, initial_balance=100000, fee=0.001):
        self.balance = initial_balance
        self.position = 0
        self.fee = fee
        self.trades = []

    def execute(self, order):
        if order.side == "BUY":
            cost = order.price * order.quantity
            fee = cost * self.fee

            if self.balance >= cost + fee:
                self.balance -= (cost + fee)
                self.position += order.quantity
                self.trades.append(order)

        elif order.side == "SELL":
            if self.position >= order.quantity:
                revenue = order.price * order.quantity
                fee = revenue * self.fee

                self.balance += (revenue - fee)
                self.position -= order.quantity
                self.trades.append(order)
