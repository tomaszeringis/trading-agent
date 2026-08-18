from datetime import datetime, timedelta, timezone
from decimal import Decimal

from app.models.domain import Bar, OrderType, PortfolioSnapshot, Side, TradeIntent
from app.portfolio.service import PortfolioService
from app.risk.engine import RiskEngine
from app.strategies.sma import SMAStrategy


def test_sma_strategy_signals():
    strategy = SMAStrategy("test_sma", {"fast_window": 2, "slow_window": 4})

    # Create bars where fast MA will cross above slow MA
    bars = [
        Bar(
            symbol="AAPL",
            timestamp=datetime.now(timezone.utc),
            open=Decimal("110"),
            high=Decimal("110"),
            low=Decimal("110"),
            close=Decimal("110"),
            volume=Decimal("1000"),
        ),
        Bar(
            symbol="AAPL",
            timestamp=datetime.now(timezone.utc),
            open=Decimal("105"),
            high=Decimal("105"),
            low=Decimal("105"),
            close=Decimal("105"),
            volume=Decimal("1000"),
        ),
        Bar(
            symbol="AAPL",
            timestamp=datetime.now(timezone.utc),
            open=Decimal("100"),
            high=Decimal("100"),
            low=Decimal("100"),
            close=Decimal("100"),
            volume=Decimal("1000"),
        ),
        Bar(
            symbol="AAPL",
            timestamp=datetime.now(timezone.utc),
            open=Decimal("105"),
            high=Decimal("105"),
            low=Decimal("105"),
            close=Decimal("105"),
            volume=Decimal("1000"),
        ),
        Bar(
            symbol="AAPL",
            timestamp=datetime.now(timezone.utc),
            open=Decimal("110"),
            high=Decimal("110"),
            low=Decimal("110"),
            close=Decimal("110"),
            volume=Decimal("1000"),
        ),
    ]

    # Fast MA (2): (105+110)/2 = 107.5
    # Slow MA (4): (101+102+105+110)/4 = 104.5
    # Fast > Slow -> BUY signal

    signal = strategy.generate_signal(bars)
    assert signal.side == Side.BUY


def test_risk_engine_rejection():
    risk = RiskEngine(config={"max_position_pct": 0.1})
    portfolio = PortfolioSnapshot(
        timestamp=datetime.now(timezone.utc),
        total_equity=Decimal("100000"),
        cash=Decimal("100000"),
        positions_value=Decimal("0"),
        unrealized_pnl=Decimal("0"),
        realized_pnl=Decimal("0"),
        gross_exposure=Decimal("0"),
        net_exposure=Decimal("0"),
    )

    # Order for 20% of equity (exceeds 10%)
    intent = TradeIntent(
        intent_id="test_intent",
        symbol="AAPL",
        side=Side.BUY,
        order_type=OrderType.MARKET,
        requested_quantity=Decimal("200"),
        strategy_id="test",
        market_data_timestamp=datetime.now(timezone.utc),
        expires_at=datetime.now(timezone.utc) + timedelta(minutes=5),
    )

    from app.models.domain import Quote

    quote = Quote(
        symbol="AAPL",
        timestamp=datetime.now(timezone.utc),
        bid=Decimal("100"),
        ask=Decimal("100"),
        bid_size=Decimal("100"),
        ask_size=Decimal("100"),
    )

    decision = risk.evaluate(intent, portfolio, [], quote=quote)
    assert decision.approved is False
    assert "MAX_POSITION_PCT_EXCEEDED" in decision.reason_codes


def test_portfolio_accounting():
    portfolio = PortfolioService(initial_cash=Decimal("100000"))

    # Mock a fill
    from app.models.domain import Fill

    fill = Fill(
        id="fill1",
        order_id="order1",
        symbol="AAPL",
        side=Side.BUY,
        quantity=Decimal("10"),
        price=Decimal("150"),
        commission=Decimal("5"),
        slippage=Decimal("0"),
        timestamp=datetime.now(timezone.utc),
    )

    portfolio.update_with_fill(fill)

    assert portfolio.cash == Decimal("100000") - (Decimal("10") * Decimal("150")) - Decimal("5")
    assert len(portfolio.get_positions()) == 1
    assert portfolio.get_positions()[0].quantity == Decimal("10")
    assert portfolio.get_positions()[0].average_price == Decimal("150")
