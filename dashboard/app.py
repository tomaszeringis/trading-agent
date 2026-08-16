from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pandas as pd
import plotly.express as px
import streamlit as st

from app.backtest.engine import BacktestEngine
from app.data.synthetic import SyntheticMarketDataProvider
from app.strategies.rsi import RSIStrategy
from app.strategies.sma import SMAStrategy

st.set_page_config(page_title="Trading Agent Dashboard", layout="wide")

st.title("Trading Agent Dashboard")

# Sidebar for navigation
page = st.sidebar.selectbox("Navigation", ["Overview", "Backtest", "Agent", "Risk"])

if page == "Overview":
    st.header("Portfolio Overview")
    col1, col2, col3, col4 = st.columns(4)
    col1.metric("Equity", "$100,000", "+0.0%")
    col2.metric("Cash", "$100,000")
    col3.metric("Unrealized P&L", "$0", "0.0%")
    col4.metric("Realized P&L", "$0")

    st.subheader("Current Positions")
    st.write("No active positions.")

elif page == "Backtest":
    st.header("Strategy Backtesting")

    with st.expander("Settings", expanded=True):
        col1, col2 = st.columns(2)
        strategy_type = col1.selectbox("Strategy", ["SMA Crossover", "RSI Mean Reversion"])
        symbol = col2.text_input("Symbol", "AAPL")

        col3, col4 = st.columns(2)
        initial_cash = col3.number_input("Initial Cash", value=100000)
        days = col4.slider("Simulation Days", 30, 365, 180)

        if strategy_type == "SMA Crossover":
            fast = st.number_input("Fast Window", value=10)
            slow = st.number_input("Slow Window", value=20)
            strategy = SMAStrategy("sma_backtest", {"fast_window": fast, "slow_window": slow})
        else:
            window = st.number_input("RSI Window", value=14)
            overbought = st.number_input("Overbought", value=70)
            oversold = st.number_input("Oversold", value=30)
            strategy = RSIStrategy(
                "rsi_backtest", {"window": window, "overbought": overbought, "oversold": oversold}
            )

    if st.button("Run Backtest"):
        provider = SyntheticMarketDataProvider()
        end = datetime.now(timezone.utc)
        start = end - timedelta(days=days)
        bars = provider.get_bars(symbol, start, end)

        engine = BacktestEngine(initial_cash=Decimal(str(initial_cash)))
        results = engine.run(symbol, bars, strategy)

        st.success("Backtest Completed!")

        col1, col2, col3 = st.columns(3)
        col1.metric("Final Equity", f"${results['final_equity']:,.2f}")
        col2.metric("Total Return", f"{results['total_return'] * 100:.2f}%")
        col3.metric("Max Drawdown", f"{results['max_drawdown'] * 100:.2f}%")

        # Equity Curve
        equity_df = pd.DataFrame(results["equity_curve"])
        fig = px.line(equity_df, x="timestamp", y="total_equity", title="Equity Curve")
        st.plotly_chart(fig, use_container_width=True)

        # Fills
        st.subheader("Trades")
        if results["fills"]:
            fills_df = pd.DataFrame(results["fills"])
            st.dataframe(fills_df)
        else:
            st.info("No trades executed during this period.")

elif page == "Agent":
    st.header("Trading Agent Control")
    st.info("The agent runs on a manual 'run once' trigger for this MVP.")

    col1, col2 = st.columns(2)
    strategy_type = col1.selectbox("Select Strategy", ["SMA Crossover", "RSI Mean Reversion"])
    symbol = col2.text_input("Symbol", "BTC/USD")

    if st.button("Run One Cycle"):
        st.warning("Manual execution triggered. Checking for signals...")
        # Mocking for now as we don't have the full DB state populated
        st.write("Fetching latest data...")
        st.write("Evaluating strategy...")
        st.write("Signal: HOLD")

elif page == "Risk":
    st.header("Risk Management")
    st.subheader("Global Controls")
    st.toggle("Trading Kill Switch", value=True, help="Disable all trading activity")

    st.subheader("Configured Limits")
    st.write("- Max Position Size: 10%")
    st.write("- Max Gross Exposure: 50%")
    st.write("- Max Daily Loss: 2%")
    st.write("- Max Orders Per Day: 20")

    st.subheader("Recent Risk Decisions")
    st.info("No recent risk decisions.")
