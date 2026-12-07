---
name: backtest-gates
description: Runs the seven validation gates on a strategy file and writes a verdict. Use before any strategy enters the registry.
---

1. Run the strategy only through research/backtest.py.
2. Compute every statistic in Table IV, taking N
   from the journal's count of trials to date.
3. Write journal/<id>.json with each gate, its value,
   and PASS or FAIL. Approve only if all seven pass.

## How to run it

From the claude-fund/ folder:

    python research/gates.py strategies/<id>.py --ticker <TICKER> --id <id>

This does steps 1 to 3: it loads adjusted daily bars into data/, runs the
strategy through research/backtest.py, computes all seven gates with N read
from journal/, and writes journal/<id>.json. It never touches registry/.

A strategy file defines `signal(bars) -> pd.Series` of +1 / 0 / -1, decided
at each bar's close; the backtester fills it at the next bar's open.
Add `--benchmark` only for sanity checks such as buy-and-hold; benchmarks
are not hypotheses and are excluded from N. Never edit a gate threshold or
the journal's trial count to make a strategy pass.

## Table IV: seven gates every strategy must pass

| # | Gate           | Test                          | Pass rule              |
|---|----------------|-------------------------------|------------------------|
| 1 | No look-ahead  | Fill at next bar's open       | Shift test passes      |
| 2 | Sample size    | Round-trip trades             | 100 or more            |
| 3 | Costs          | Fees and slippage x2          | Still profitable       |
| 4 | Unseen data    | Last 30% held out             | Sharpe >= 0.5          |
| 5 | Walk-forward   | Six rolling windows           | Profitable in 5 of 6   |
| 6 | Significance   | t-statistic, t = SR * sqrt(Y) | t > 3.0                |
| 7 | Selection bias | Deflated Sharpe ratio         | DSR >= 0.95            |

N for gate 7 is `n_trials_to_date`: every hypothesis ever logged in journal/,
passed or failed. A fund that forgets its failures overstates its successes.

How each gate is computed in research/gates.py:
- No look-ahead: the signal at 25 dates must not change when all later bars
  are deleted (truncation test).
- Costs: base is 5 bps fee + 5 bps slippage per unit of turnover; gate 3
  doubles both. Gates 4 to 7 use base costs.
- Walk-forward: the history split into six consecutive windows.
- Selection bias: N is floored at 2; the Sharpe variance across trials comes
  from the journal, and is never taken below 1/T.
