"""Free daily bars from yfinance, adjusted for splits and dividends.

Raw files land in data/ and are never edited by hand. Timestamps are UTC.
Known trap: a universe built from today's ticker list has survivorship bias;
single-ticker tests of a live ETF such as SPY are not affected.
"""
import hashlib
from pathlib import Path

import pandas as pd

DATA = Path(__file__).resolve().parent.parent / "data"


def load(ticker, refresh=False):
    """Return daily OHLCV bars for ticker, downloading once into data/."""
    path = DATA / f"{ticker.upper()}_daily.parquet"
    if refresh or not path.exists():
        import yfinance as yf
        raw = yf.download(ticker, period="max", auto_adjust=True,
                          progress=False, multi_level_index=False)
        if raw.empty:
            raise ValueError(f"no data returned for {ticker}")
        bars = raw.rename(columns=str.lower)[["open", "high", "low", "close", "volume"]]
        bars.index = pd.DatetimeIndex(bars.index).tz_localize("UTC")
        bars.index.name = "date"
        DATA.mkdir(exist_ok=True)
        bars.to_parquet(path)
    return pd.read_parquet(path), path


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()
