def calculate_pnl(simulator, last_price):
    return simulator.balance + simulator.position * last_price
