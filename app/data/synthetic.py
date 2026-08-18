from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import List, Optional

import numpy as np
import pandas as pd

from app.data.provider import MarketDataProvider
from app.models.domain import Bar, Quote


class SyntheticMarketDataProvider(MarketDataProvider):
    def __init__(self, seed: int = 42):
        self.seed = seed

    def get_bars(
        self, symbol: str, start: datetime, end: datetime, timeframe: str = "1d"
    ) -> List[Bar]:
        np.random.seed(self.seed + hash(symbol) % 1000)

        delta = end - start
        if timeframe == "1d":
            periods = max(1, delta.days)
            freq = "d"
        elif timeframe == "1h":
            periods = max(1, int(delta.total_seconds() / 3600))
            freq = "h"
        elif "Min" in timeframe:
            try:
                mins = int(timeframe.replace("Min", ""))
            except ValueError:
                mins = 5
            periods = max(1, int(delta.total_seconds() / (60 * mins)))
            freq = f"{mins}min"
        else:
            periods = max(1, int(delta.total_seconds() / 3600))
            freq = "h"

        dates = pd.date_range(start=start, periods=periods, freq=freq)

        # Random walk for price
        returns = np.random.normal(0.0001, 0.01, periods)
        price = 100.0 * np.exp(np.cumsum(returns))

        bars = []
        for i, dt in enumerate(dates):
            p = price[i]
            volatility = 0.005 * p

            open_p = p
            high_p = p + abs(np.random.normal(0, volatility))
            low_p = p - abs(np.random.normal(0, volatility))
            close_p = p + np.random.normal(0, volatility / 2)

            # Ensure high/low are actually high/low
            high_p = max(high_p, open_p, close_p)
            low_p = min(low_p, open_p, close_p)

            volume = Decimal(str(int(np.random.uniform(1000, 100000))))

            bars.append(
                Bar(
                    symbol=symbol,
                    timestamp=dt.to_pydatetime(),
                    open=Decimal(str(round(open_p, 4))),
                    high=Decimal(str(round(high_p, 4))),
                    low=Decimal(str(round(low_p, 4))),
                    close=Decimal(str(round(close_p, 4))),
                    volume=volume,
                    provider="synthetic",
                )
            )

        return bars

    def get_latest_bar(self, symbol: str) -> Optional[Bar]:
        # For simplicity, generate one bar for current time
        now = datetime.now(timezone.utc)
        bars = self.get_bars(symbol, now - timedelta(days=1), now)
        return bars[-1] if bars else None

    def get_quote(self, symbol: str) -> Optional[Quote]:
        bar = self.get_latest_bar(symbol)
        if not bar:
            return None

        price = bar.close
        return Quote(
            symbol=symbol,
            timestamp=bar.timestamp,
            bid=price - Decimal("0.05"),
            ask=price + Decimal("0.05"),
            bid_size=Decimal("100"),
            ask_size=Decimal("100"),
            provider="synthetic",
        )
