from datetime import datetime, timezone
from decimal import Decimal
from typing import List, Optional

from alpaca.data.enums import DataFeed
from alpaca.data.historical import StockHistoricalDataClient
from alpaca.data.requests import StockBarsRequest, StockLatestQuoteRequest
from alpaca.data.timeframe import TimeFrame

from app.core.config import settings
from app.data.provider import MarketDataProvider
from app.models.domain import Bar, Quote


class AlpacaMarketDataProvider(MarketDataProvider):
    def __init__(self):
        if not settings.ALPACA_API_KEY or not settings.ALPACA_SECRET_KEY:
            raise ValueError("ALPACA_API_KEY and ALPACA_SECRET_KEY must be set")

        self.client = StockHistoricalDataClient(
            api_key=settings.ALPACA_API_KEY,
            secret_key=settings.ALPACA_SECRET_KEY,
        )
        self.feed = settings.ALPACA_DATA_FEED

    def get_bars(
        self, symbol: str, start: datetime, end: datetime, timeframe: str = "1d"
    ) -> List[Bar]:
        # Alpaca expects timezone-aware datetimes
        if start.tzinfo is None:
            start = start.replace(tzinfo=timezone.utc)
        if end.tzinfo is None:
            end = end.replace(tzinfo=timezone.utc)

        # Map timeframe string to Alpaca TimeFrame
        if timeframe == "1d":
            tf = TimeFrame.Day
        elif timeframe == "1h":
            tf = TimeFrame.Hour
        elif timeframe == "1Min":
            tf = TimeFrame.Minute
        elif timeframe == "5Min":
            tf = TimeFrame(5, TimeFrame.Minute)
        elif timeframe == "15Min":
            tf = TimeFrame(15, TimeFrame.Minute)
        else:
            # Default to Hour if not recognized, or try to parse
            tf = TimeFrame.Hour

        request_params = StockBarsRequest(
            symbol_or_symbols=symbol,
            timeframe=tf,
            start=start,
            end=end,
            feed=DataFeed(self.feed) if self.feed else DataFeed.IEX,
        )

        bars_data = self.client.get_stock_bars(request_params)

        # In newer alpaca-py versions, it might return a dict-like object
        # but usually it's a BarSet that has a data attribute or .df

        if not bars_data.data or symbol not in bars_data.data:
            return []

        symbol_bars = bars_data.data[symbol]

        res = []
        for b in symbol_bars:
            res.append(
                Bar(
                    symbol=symbol,
                    timestamp=b.timestamp,
                    open=Decimal(str(b.open)),
                    high=Decimal(str(b.high)),
                    low=Decimal(str(b.low)),
                    close=Decimal(str(b.close)),
                    volume=Decimal(str(b.volume)),
                    vwap=Decimal(str(b.vwap)) if hasattr(b, "vwap") else None,
                    trade_count=int(b.trade_count) if hasattr(b, "trade_count") else None,
                    provider="alpaca",
                    feed=self.feed,
                )
            )
        return res

    def get_latest_bar(self, symbol: str) -> Optional[Bar]:
        # For simplicity in paper trading MVP, we fetch the most recent daily bar
        # In a real-time scenario, we'd use LatestBarRequest
        from datetime import timedelta

        now = datetime.now(timezone.utc)
        # Fetch last 3 days to ensure we hit a trading day
        bars = self.get_bars(symbol, now - timedelta(days=3), now)
        return bars[-1] if bars else None

    def get_quote(self, symbol: str) -> Optional[Quote]:
        request_params = StockLatestQuoteRequest(
            symbol_or_symbols=symbol, feed=DataFeed(self.feed) if self.feed else DataFeed.IEX
        )
        res = self.client.get_stock_latest_quote(request_params)

        if not res or symbol not in res:
            return None

        q = res[symbol]
        return Quote(
            symbol=symbol,
            timestamp=q.timestamp,
            bid=Decimal(str(q.bid_price)),
            ask=Decimal(str(q.ask_price)),
            bid_size=Decimal(str(q.bid_size)),
            ask_size=Decimal(str(q.ask_size)),
            provider="alpaca",
            feed=self.feed,
        )
