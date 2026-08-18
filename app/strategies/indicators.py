from typing import Dict

import pandas as pd


def calculate_sma(df: pd.DataFrame, window: int) -> pd.Series:
    close = df["close"].astype(float)
    return close.rolling(window=window).mean()


def calculate_ema(df: pd.DataFrame, window: int) -> pd.Series:
    close = df["close"].astype(float)
    return close.ewm(span=window, adjust=False).mean()


def calculate_rsi(df: pd.DataFrame, window: int) -> pd.Series:
    close = df["close"].astype(float)
    delta = close.diff()
    gain = (delta.where(delta > 0, 0)).rolling(window=window).mean()
    loss = (-delta.where(delta < 0, 0)).rolling(window=window).mean()
    rs = gain / loss
    return 100 - (100 / (1 + rs))


def calculate_atr(df: pd.DataFrame, window: int) -> pd.Series:
    high = df["high"].astype(float)
    low = df["low"].astype(float)
    close = df["close"].astype(float)
    high_low = high - low
    high_close = (high - close.shift()).abs()
    low_close = (low - close.shift()).abs()
    ranges = pd.concat([high_low, high_close, low_close], axis=1)
    true_range = ranges.max(axis=1)
    return true_range.rolling(window=window).mean()


def calculate_bollinger_bands(
    df: pd.DataFrame, window: int, num_std: float = 2.0
) -> Dict[str, pd.Series]:
    close = df["close"].astype(float)
    sma = close.rolling(window=window).mean()
    std = close.rolling(window=window).std()
    return {"middle": sma, "upper": sma + (std * num_std), "lower": sma - (std * num_std)}


def calculate_volume_zscore(df: pd.DataFrame, window: int) -> pd.Series:
    volume = df["volume"].astype(float)
    avg_vol = volume.rolling(window=window).mean()
    std_vol = volume.rolling(window=window).std()
    return (volume - avg_vol) / std_vol


def calculate_vwap(df: pd.DataFrame) -> pd.Series:
    volume = df["volume"].astype(float).values
    price = df["close"].astype(float).values
    return pd.Series((price * volume).cumsum() / volume.cumsum(), index=df.index)


def calculate_rolling_high(df: pd.DataFrame, window: int) -> pd.Series:
    high = df["high"].astype(float)
    return high.rolling(window=window).max()


def calculate_rolling_low(df: pd.DataFrame, window: int) -> pd.Series:
    low = df["low"].astype(float)
    return low.rolling(window=window).min()
