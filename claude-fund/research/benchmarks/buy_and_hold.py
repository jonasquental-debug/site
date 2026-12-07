"""Benchmark, not a hypothesis: always long. Used to sanity-check the gates."""
import pandas as pd


def signal(bars):
    return pd.Series(1.0, index=bars.index)
