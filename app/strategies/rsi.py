from typing import Any, Dict, List, Optional

import pandas as pd

from app.models.domain import Bar, Side, Signal
from app.strategies.base import Strategy


class RSIStrategy(Strategy):
    def __init__(self, strategy_id: str, parameters: Optional[Dict[str, Any]] = None):
        super().__init__(strategy_id, parameters)
        self.window = self.parameters.get("window", 14)
        self.overbought = self.parameters.get("overbought", 70)
        self.oversold = self.parameters.get("oversold", 30)

    def generate_signal(self, bars: List[Bar]) -> Signal:
        if len(bars) < self.window + 1:
            return Signal(
                symbol=bars[-1].symbol if bars else "UNKNOWN",
                side=Side.HOLD,
                timestamp=bars[-1].timestamp if bars else pd.Timestamp.now(),
            )

        df = pd.DataFrame([b.model_dump() for b in bars])

        delta = df["close"].diff()
        gain = (delta.where(delta > 0, 0)).rolling(window=self.window).mean()
        loss = (-delta.where(delta < 0, 0)).rolling(window=self.window).mean()

        rs = gain / loss
        df["rsi"] = 100 - (100 / (1 + rs))

        last_row = df.iloc[-1]
        prev_row = df.iloc[-2]

        side = Side.HOLD
        if prev_row["rsi"] < self.oversold and last_row["rsi"] >= self.oversold:
            side = Side.BUY
        elif prev_row["rsi"] > self.overbought and last_row["rsi"] <= self.overbought:
            side = Side.SELL

        return Signal(
            symbol=last_row["symbol"],
            side=side,
            price=last_row["close"],
            timestamp=last_row["timestamp"],
        )
