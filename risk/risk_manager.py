class RiskManager:

    def __init__(self, max_position_size=0.1):
        self.max_position_size = max_position_size

    def get_position_size(self, balance, price):
        return (balance * self.max_position_size) / price

    def get_contract_size_by_risk(
        self,
        *,
        balance: float,
        entry_price: float,
        stop_price: float,
        contract_value: float,
    ) -> float:
        """
        Risk-based contract sizing.

        risk_amount = balance * max_position_size
        loss_per_contract ≈ abs(entry - stop) * contract_value
        contracts = risk_amount / loss_per_contract
        """
        balance = float(balance)
        entry_price = float(entry_price)
        stop_price = float(stop_price)
        contract_value = max(float(contract_value), 1e-12)
        stop_distance = abs(entry_price - stop_price)
        if balance <= 0 or stop_distance <= 0:
            return 0.0
        risk_amount = balance * float(self.max_position_size)
        loss_per_contract = stop_distance * contract_value
        if loss_per_contract <= 0:
            return 0.0
        return risk_amount / loss_per_contract

    def evaluate_trade(
    self,
    *,
    signal,
    current_position,
    balance,
    price,
    stop_loss_pct,
    rr=2.0
    ):
        if signal == "HOLD":
            return {"approved": False}

        # ❗ KEY FIX: prevent overtrading
        if current_position and current_position.is_open:
            return {"approved": False}

        risk_amount = balance * self.max_position_size
        stop_distance = price * stop_loss_pct

        if stop_distance <= 0:
            return {"approved": False}

        size = risk_amount / stop_distance

        if signal == "BUY":
            sl = price - stop_distance
            tp = price + stop_distance * rr
            side = "LONG"
        else:
            sl = price + stop_distance
            tp = price - stop_distance * rr
            side = "SHORT"

        return {
            "approved": True,
            "side": side,
            "size": size,
            "sl": sl,
            "tp": tp
        }