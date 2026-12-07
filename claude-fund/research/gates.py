"""The seven validation gates of Table IV, computed for one strategy file.

Usage, from the claude-fund/ folder:
    python research/gates.py strategies/H-0001.py --ticker SPY --id H-0001
    python research/gates.py research/benchmarks/buy_and_hold.py \
        --ticker SPY --id BENCH-SPY --benchmark

A strategy file defines `signal(bars) -> pd.Series` of +1 / 0 / -1, set at
each bar's close. This script writes journal/<id>.json with every gate, its
value, and PASS or FAIL. It never writes to registry/: only the Validator does.
"""
import argparse
import importlib.util
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from backtest import backtest, deflated_sharpe  # noqa: E402
import data  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
JOURNAL = ROOT / "journal"
FEE_BPS, SLIP_BPS = 5, 5


# --- statistics --------------------------------------------------------------

def sharpe(daily):
    """Annualized Sharpe ratio, eq. (1)."""
    sd = daily.std()
    return float(np.sqrt(252) * daily.mean() / sd) if sd > 0 else 0.0


def total_return(daily):
    return float((1 + daily).prod() - 1)


def max_drawdown(daily):
    equity = (1 + daily).cumprod()
    return float((equity / equity.cummax() - 1).min())


def round_trips(signal):
    """Completed trades: each time a held position is closed or flipped."""
    side = np.sign(signal.shift(1).fillna(0))
    prev = side.shift(1).fillna(0)
    return int(((prev != 0) & (side != prev)).sum())


def lookahead_ok(strategy, bars, checks=25):
    """Truncation (shift) test: the signal at bar t must not change when every
    bar after t is deleted. A strategy that peeks at the future fails."""
    full = strategy(bars).fillna(0)
    start = max(len(bars) // 5, 2)
    for i in np.linspace(start, len(bars) - 2, checks).astype(int):
        cut = strategy(bars.iloc[: i + 1]).fillna(0)
        if not np.isclose(cut.iloc[-1], full.iloc[i]):
            return False, str(bars.index[i].date())
    return True, None


def walk_forward(daily, windows=6):
    """Split the history into consecutive windows; return each one's total return."""
    return [total_return(w) for w in np.array_split(daily, windows)]


def trial_history(current_id):
    """N and the cross-trial Sharpe variance, from every trial in the journal.
    Benchmarks are not trials. The current idea counts toward N."""
    srs, ids = [], set()
    for f in JOURNAL.glob("*.json"):
        rec = json.loads(f.read_text())
        if rec.get("kind") == "benchmark" or "gates" not in rec:
            continue
        ids.add(rec.get("id", f.stem))
        if "sr_daily" in rec:
            srs.append(rec["sr_daily"])
    ids.add(current_id)
    return len(ids), srs


# --- the gates ---------------------------------------------------------------

def run_gates(strategy, bars, trial_id, benchmark=False):
    sig = strategy(bars).reindex(bars.index).fillna(0)
    daily = backtest(bars, sig, FEE_BPS, SLIP_BPS)
    daily2x = backtest(bars, sig, 2 * FEE_BPS, 2 * SLIP_BPS)
    years = len(daily) / 252
    sr = sharpe(daily)

    split = int(len(daily) * 0.7)
    unseen = daily.iloc[split:]
    wf = walk_forward(daily)

    if benchmark:
        n_trials, srs = 1, []
    else:
        n_trials, srs = trial_history(trial_id)
    # Eq. (3) is undefined for N = 1, so N is floored at 2 (slightly stricter).
    n_eff = max(n_trials, 2)
    # Dispersion of Sharpe across trials. With too few trials to measure it, use
    # the sampling variance of a zero-skill Sharpe, 1/T, and never less.
    sr_var = max(float(np.var(srs, ddof=1)) if len(srs) >= 2 else 0.0, 1 / len(daily))
    dsr = float(deflated_sharpe(daily, n_eff, sr_var))

    la_ok, la_where = lookahead_ok(strategy, bars)
    trips = round_trips(sig)
    t_stat = sr * np.sqrt(years)

    gates = [
        ("No look-ahead", "shift test passes",
         "pass" if la_ok else f"signal changed when future removed ({la_where})", la_ok),
        ("Sample size", "round-trip trades >= 100", trips, trips >= 100),
        ("Costs", "profitable at fees+slippage x2",
         f"{total_return(daily2x):+.1%} total", total_return(daily2x) > 0),
        ("Unseen data", "Sharpe >= 0.5 on last 30%",
         round(sharpe(unseen), 2), sharpe(unseen) >= 0.5),
        ("Walk-forward", "profitable in 5 of 6 windows",
         f"{sum(r > 0 for r in wf)} of 6", sum(r > 0 for r in wf) >= 5),
        ("Significance", "t-statistic > 3.0", round(t_stat, 2), t_stat > 3.0),
        ("Selection bias", "deflated Sharpe >= 0.95", round(dsr, 3), dsr >= 0.95),
    ]
    rows = [{"gate": g, "rule": r, "value": v, "result": "PASS" if ok else "FAIL"}
            for g, r, v, ok in gates]
    failed = [r["gate"] for r in rows if r["result"] == "FAIL"]

    return {
        "summary": {
            "start": str(daily.index[0].date()), "end": str(daily.index[-1].date()),
            "years": round(years, 1), "sharpe": round(sr, 2),
            "annual_return": round((1 + total_return(daily)) ** (1 / years) - 1, 4),
            "annual_vol": round(float(daily.std() * np.sqrt(252)), 4),
            "max_drawdown": round(max_drawdown(daily), 4),
            "unseen_from": str(unseen.index[0].date()),
            "walk_forward_returns": [round(r, 4) for r in wf],
            "n_trials_to_date": n_trials, "sr_var_used": sr_var,
        },
        "sr_daily": float(daily.mean() / daily.std()),
        "gates": rows,
        "verdict": "REJECT" if failed else "APPROVE",
        "failed_gate": failed[0] if failed else None,
        "failed_gates": failed,
    }


def load_strategy(path):
    spec = importlib.util.spec_from_file_location("strategy", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.signal


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("strategy")
    p.add_argument("--ticker", required=True)
    p.add_argument("--id", required=True)
    p.add_argument("--benchmark", action="store_true",
                   help="sanity check, not a trial: excluded from N")
    p.add_argument("--refresh", action="store_true", help="re-download data")
    a = p.parse_args(argv)

    bars, path = data.load(a.ticker, refresh=a.refresh)
    result = run_gates(load_strategy(a.strategy), bars, a.id, a.benchmark)

    out = JOURNAL / f"{a.id}.json"
    rec = json.loads(out.read_text()) if out.exists() else {}
    rec.update({
        "id": a.id, "kind": "benchmark" if a.benchmark else "trial",
        "author": rec.get("author", "validator"), "strategy": a.strategy,
        "inputs": [str(path.relative_to(ROOT))],
        "data_sha256": data.sha256(path),
        **result, "ts": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    })
    JOURNAL.mkdir(exist_ok=True)
    out.write_text(json.dumps(rec, indent=2) + "\n")

    s = result["summary"]
    print(f"{a.id} on {a.ticker}, {s['start']} to {s['end']} ({s['years']} years)")
    print(f"Sharpe {s['sharpe']}  return {s['annual_return']:.1%}/yr  "
          f"vol {s['annual_vol']:.1%}  max drawdown {s['max_drawdown']:.1%}  N={s['n_trials_to_date']}\n")
    for r in result["gates"]:
        print(f"  {r['result']}  {r['gate']:<15} {str(r['value']):<28} ({r['rule']})")
    print(f"\nVerdict: {result['verdict']}  ->  {out.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
