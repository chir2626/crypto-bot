class Trade:
    def __init__(self, side, entry, exit, size, pnl):
        self.side = side
        self.entry = entry
        self.exit = exit
        self.size = size
        self.pnl = pnl


class TradeTracker:
    def __init__(self):
        self.trades = []

    def log_trade(self, trade):
        self.trades.append(trade)

    def summary(self):
        total = len(self.trades)
        wins = sum(1 for t in self.trades if t.pnl > 0)
        losses = total - wins

        total_pnl = sum(t.pnl for t in self.trades)

        avg_pnl = total_pnl / total if total > 0 else 0

        return {
            "total_trades": total,
            "wins": wins,
            "losses": losses,
            "win_rate": (wins / total * 100) if total > 0 else 0,
            "total_pnl": total_pnl,
            "avg_pnl": avg_pnl
        }