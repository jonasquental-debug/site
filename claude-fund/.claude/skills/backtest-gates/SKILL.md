---
name: backtest-gates
description: Runs the seven validation gates on a strategy file and writes a verdict. Use before any strategy enters the registry.
---

1. Run the strategy only through research/backtest.py.
2. Compute every statistic in Table IV, taking N
   from the journal's count of trials to date.
3. Write journal/<id>.json with each gate, its value,
   and PASS or FAIL. Approve only if all seven pass.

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
