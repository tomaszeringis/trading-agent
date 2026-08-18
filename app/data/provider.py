from abc import ABC, abstractmethod
from datetime import datetime
from typing import List, Optional, Protocol, runtime_checkable

from app.models.domain import Bar, Quote


@runtime_checkable
class MarketDataAdapter(Protocol):
    async def get_latest_quote(self, symbol: str) -> Optional[Quote]:
        """Return the latest quote for the symbol"""
        ...

    async def get_historical_bars(
        self, symbol: str, start: datetime, end: datetime, timeframe: str = "1d"
    ) -> List[Bar]:
        """Return historical bars for the symbol"""
        ...

    def get_provider_name(self) -> str:
        """Return the name of the provider"""
        ...


class MarketDataProvider(ABC):
    @abstractmethod
    def get_bars(
        self, symbol: str, start: datetime, end: datetime, timeframe: str = "1d"
    ) -> List[Bar]:
        pass

    @abstractmethod
    def get_latest_bar(self, symbol: str) -> Optional[Bar]:
        pass

    @abstractmethod
    def get_quote(self, symbol: str) -> Optional[Quote]:
        """Return the latest quote for the symbol"""
        pass
