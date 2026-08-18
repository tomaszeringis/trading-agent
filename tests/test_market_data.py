from datetime import datetime, timezone
from decimal import Decimal
from unittest.mock import MagicMock, patch

import pytest

from app.data.alpaca import AlpacaMarketDataProvider
from app.data.synthetic import SyntheticMarketDataProvider


@pytest.fixture
def mock_settings():
    with patch("app.data.alpaca.settings") as mock:
        mock.ALPACA_API_KEY = "test_key"
        mock.ALPACA_SECRET_KEY = "test_secret"
        mock.ALPACA_DATA_FEED = "iex"
        yield mock


def test_alpaca_get_quote(mock_settings):
    with patch("app.data.alpaca.StockHistoricalDataClient"):
        provider = AlpacaMarketDataProvider()

        mock_quote = MagicMock()
        mock_quote.timestamp = datetime.now(timezone.utc)
        mock_quote.bid_price = 150.0
        mock_quote.ask_price = 150.10
        mock_quote.bid_size = 100
        mock_quote.ask_size = 200

        provider.client.get_stock_latest_quote.return_value = {"AAPL": mock_quote}

        quote = provider.get_quote("AAPL")

        assert quote.symbol == "AAPL"
        assert quote.bid == Decimal("150.0")
        assert quote.ask == Decimal("150.1")
        assert quote.provider == "alpaca"


def test_synthetic_get_quote():
    provider = SyntheticMarketDataProvider()
    quote = provider.get_quote("AAPL")

    assert quote.symbol == "AAPL"
    assert quote.bid > 0
    assert quote.ask > quote.bid
    assert quote.provider == "synthetic"
