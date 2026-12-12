#!/usr/bin/env python3
"""
A44, a check of the alarm threshold by holding the load at it (12/12, the user's request after the decision: "57.7 is an
odd point to break, it must have been random, run one more test"; the check is written in A44 before it runs).

1 pod, fresh, 60 s idle, the ladder's two warm-up steps (50% and 70% of v15's capacity, 34.4 and 48.1 rps), then
HOLD_STEPS steps of 90 s at the alarm threshold S(1) = 56.8 rps (latency_curve_p_rule.md, 7 ladders). Each step is
measured exactly as a ladder step (latency_curve.step: three ingress readings at +60 / +75 / +89 s, k6, power), and it
breaks when any of its three readings is above the NFR. Steps with a battery sample are repeated on AC power.

No LLM; the detector must be off and no HPA / ScaledObject may exist.
  python3 5-ml-training/data_study/latency_curve_hold.py --run 1 [--rate 56.8] [--steps 30]
      -> data_study/latency_curve/hold1.csv, and a summary printed at the end
"""
import argparse
import sys
import time
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import latency_curve as lc  # noqa: E402

WARMUP = (0.50, 0.70)


def broke(row):
    p95 = [row.get(f"p95_{t}") for t in lc.READ_AT]
    err = [row.get(f"err_{t}") for t in lc.READ_AT]
    return any(v is not None and v > lc.NFR_P95 for v in p95) or any(v is not None and v > lc.NFR_ERR for v in err)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", type=int, required=True)
    ap.add_argument("--rate", type=float, default=56.8)
    ap.add_argument("--steps", type=int, default=30)
    a = ap.parse_args()
    lc.preflight()
    lc.OUT.mkdir(exist_ok=True)
    path = lc.OUT / f"hold{a.run}.csv"
    if path.exists():
        path.rename(path.with_name(f"hold{a.run}.{datetime.now():%Y%m%d_%H%M%S}.csv"))
    k6_log = lc.ML / "runs" / f"latency_curve_hold{a.run}_{datetime.now():%Y%m%d_%H%M}.k6.log"
    lc.make_token_pool()
    lc.wait_for_ac()
    if not lc.restart_and_wait(1):
        print("  pods not ready in time; going on", flush=True)
    time.sleep(lc.IDLE_S)
    plan = [("warm-up", round(s * lc.CAP[1], 1)) for s in WARMUP] + [("hold", a.rate)] * a.steps
    rows, held = [], []
    for i, (kind, rate) in enumerate(plan):
        while True:
            lc.wait_for_ac()
            row = lc.step(a.run, 1, kind, rate, k6_log)
            row["broke"] = broke(row)
            rows.append(row)
            lc.save(rows, path)
            if row["power"] == "AC":
                break
            print(f"  step {i + 1}: battery during the step, repeating it on AC power", flush=True)
        if kind == "hold":
            held.append(row["broke"])
        f = lambda x: "-" if x is None else f"{x:.3f}"
        print(f"  {kind} {i + 1:2d} {rate:5.1f} rps: got {row.get('tp_89') or 0:5.1f}, ingress p95 {f(row['p95_60'])} / "
              f"{f(row['p95_75'])} / {f(row['p95_89'])} s, errors {100 * (row.get('err_89') or 0):.2f}%, "
              f"{'BROKE' if row['broke'] else 'clean'}, {row['power']}", flush=True)
    lc.scale(1)
    k = sum(held)
    print(f"\nhold at {a.rate} rps: {k} of {len(held)} steps broke ({100 * k / max(1, len(held)):.1f}%)", flush=True)
    print(f"done: {path}", flush=True)


if __name__ == "__main__":
    main()
