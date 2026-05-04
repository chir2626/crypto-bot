def calculate_pnl(simulator, last_price):
    cv = getattr(simulator, "contract_value", 1.0)
    return simulator.balance + simulator.position * last_price * cv
