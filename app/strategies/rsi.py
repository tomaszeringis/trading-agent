import uuid
from typing import Any, Dict, List, Optional

import pandas as pd

from app.models.domain import Bar, Side, Signal, SignalEvidence
from app.strategies.base import Strategy


class RSIStrategy(Strategy):
    def __init__(self, strategy_id: str, parameters: Optional[Dict[str, Any]] = None):
        super().__init__(strategy_id, parameters)
        self.window = self.parameters.get("window", 14)
        self.overbought = self.parameters.get("overbought", 70)
        self.oversold = self.parameters.get("oversold", 30)

    def generate_signal(self, bars: List[Bar]) -> Signal:
        symbol = bars[-1].symbol if bars else "UNKNOWN"
        timestamp = bars[-1].timestamp if bars else pd.Timestamp.now()

        if len(bars) < self.window + 1:
            return Signal(
                signal_id=str(uuid.uuid4()),
                symbol=symbol,
                side=Side.HOLD,
                direction="neutral",
                timestamp=timestamp,
                strategy_id=self.strategy_id,
            )

        df = pd.DataFrame([b.model_dump() for b in bars])

        delta = df["close"].diff()
        gain = (delta.where(delta > 0, 0)).rolling(window=self.window).mean()
        loss = (-delta.where(delta < 0, 0)).rolling(window=self.window).mean()

        rs = gain / loss
        df["rsi"] = 100 - (100 / (1 + rs))

        last_row = df.iloc[-1]
        rsi = float(last_row["rsi"])

        side = Side.HOLD
        direction = "neutral"
        conditions = []

        if rsi < self.oversold:
            side = Side.BUY
            direction = "long"
            conditions.append("RSI_OVERSOLD")
        elif rsi > self.overbought:
            side = Side.SELL
            direction = "short"
            conditions.append("RSI_OVERBOUGHT")

        evidence = SignalEvidence(
            features={"rsi": rsi, "close": float(last_row["close"])},
            conditions=conditions,
            reasoning=f"RSI({self.window})={rsi:.2f}",
        )

        return Signal(
            signal_id=str(uuid.uuid4()),
            symbol=symbol,
            side=side,
            direction=direction,
            timestamp=last_row["timestamp"],
            strategy_id=self.strategy_id,
            evidence=evidence,
        )
