from abc import ABC, abstractmethod
from datetime import datetime
from typing import List, Optional

from app.models.domain import Bar


class MarketDataProvider(ABC):
    @abstractmethod
    def get_bars(
        self, symbol: str, start: datetime, end: datetime, timeframe: str = "1d"
    ) -> List[Bar]:
        pass

    @abstractmethod
    def get_latest_bar(self, symbol: str) -> Optional[Bar]:
        pass
