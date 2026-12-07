import numpy as np
import pandas as pd
import pytest

from backtest import backtest, deflated_sharpe
import gates


def bars_from(opens):
    idx = pd.date_range("2020-01-01", periods=len(opens), freq="B", tz="UTC")
    o = pd.Series(opens, index=idx, dtype=float)
    return pd.DataFrame({"open": o, "high": o, "low": o, "close": o, "volume": 1.0})


# --- next-bar fill -----------------------------------------------------------

def test_signal_at_close_fills_at_next_open():
    # Price doubles from open 1 to open 2. A signal set at close of day 0
    # enters at open of day 1 and must earn open1 -> open2, nothing earlier.
    bars = bars_from([100, 100, 200, 200, 200])
    sig = pd.Series([1, 0, 0, 0, 0], index=bars.index, dtype=float)
    r = backtest(bars, sig, fee_bps=0, slip_bps=0)
    assert r.iloc[0] == 0          # day 0: no position yet
    assert r.iloc[1] == pytest.approx(1.0)  # day 1: held open1 -> open2
    assert (r.iloc[2:] == 0).all()  # flat afterwards


def test_signal_on_the_jump_day_does_not_capture_the_jump():
    # Deciding at close of day 1 is too late for the open1 -> open2 move.
    bars = bars_from([100, 100, 200, 200, 200])
    sig = pd.Series([0, 1, 0, 0, 0], index=bars.index, dtype=float)
    r = backtest(bars, sig, fee_bps=0, slip_bps=0)
    assert r.sum() == 0


def test_last_bar_has_no_return():
    bars = bars_from([100, 101, 102])
    r = backtest(bars, pd.Series(1.0, index=bars.index), 0, 0)
    assert len(r) == 2


# --- cost model --------------------------------------------------------------

def test_entry_pays_fee_plus_slippage_once():
    bars = bars_from([100] * 6)
    sig = pd.Series(1.0, index=bars.index)
    r = backtest(bars, sig, fee_bps=5, slip_bps=5)
    assert r.iloc[1] == pytest.approx(-0.0010)  # 10 bps on entry
    assert (r.iloc[2:] == 0).all()             # holding is free


def test_flip_pays_double_and_exit_pays_once():
    bars = bars_from([100] * 6)
    sig = pd.Series([1, -1, 0, 0, 0, 0], index=bars.index, dtype=float)
    r = backtest(bars, sig, fee_bps=5, slip_bps=5)
    assert r.iloc[1] == pytest.approx(-0.0010)  # enter long
    assert r.iloc[2] == pytest.approx(-0.0020)  # long -> short: turnover 2
    assert r.iloc[3] == pytest.approx(-0.0010)  # short -> flat


def test_doubling_costs_doubles_the_charge():
    bars = bars_from([100] * 6)
    sig = pd.Series([1, 0, 1, 0, 1, 0], index=bars.index, dtype=float)
    base = backtest(bars, sig, 5, 5).sum()
    assert backtest(bars, sig, 10, 10).sum() == pytest.approx(2 * base)


# --- gates -------------------------------------------------------------------

def random_bars(n=3000, seed=0):
    rng = np.random.default_rng(seed)
    return bars_from(100 * np.exp(np.cumsum(rng.normal(0.0003, 0.01, n))))


def test_shift_test_catches_a_strategy_that_peeks():
    bars = random_bars()
    honest = lambda b: np.sign(b["close"] - b["close"].shift(20))
    cheat = lambda b: np.sign(b["close"].shift(-1) - b["close"])
    assert gates.lookahead_ok(honest, bars)[0]
    assert not gates.lookahead_ok(cheat, bars)[0]


def test_round_trips_count_exits_and_flips():
    idx = pd.date_range("2020-01-01", periods=7, freq="B")
    sig = pd.Series([1, 1, 0, -1, 1, 0, 0], index=idx, dtype=float)
    # positions (shifted): 0,1,1,0,-1,1,0 -> exit, flip, exit = 3
    assert gates.round_trips(sig) == 3


def test_deflated_sharpe_falls_as_trials_rise():
    daily = pd.Series(np.random.default_rng(1).normal(0.0005, 0.01, 2500))
    dsr = [deflated_sharpe(daily, n, 1 / 2500) for n in (2, 10, 100, 1000)]
    assert all(a > b for a, b in zip(dsr, dsr[1:]))


def test_noise_strategy_is_rejected():
    bars = random_bars(seed=3)
    rng = np.random.default_rng(4)
    noise = lambda b: pd.Series(rng.choice([-1.0, 1.0], len(b)), index=b.index)
    res = gates.run_gates(lambda b: noise(b).reindex(b.index), bars, "T-noise", benchmark=True)
    assert res["verdict"] == "REJECT"
