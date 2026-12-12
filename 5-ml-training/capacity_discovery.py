#!/usr/bin/env python3
"""
Capacity discovery, phase 2 (2026-10-22; v15, 2026-11-23: 750m pods, 1-5 pods, repeated runs): the capacity of each
replica count in terms of the NFRs.

For each replica count (1..MAX_PODS), fresh pods, then the request mix of the
experiments (4-load-testing/k6/lib/mix.js) at a fixed arrival rate (open model) for STEP_S seconds per step,
rising step by step. After each step one reading at the ingress (nfr_metrics.py, 1 m windows: only this step):
  safe       the highest rate with p95 <= SAFE_P95 (0.25 s: headroom below the 0.35 s objective for the time a
             scale-up takes) and errors <= SAFE_ERR;
  slo_limit  the first rate with p95 > SLO_P95 (0.35 s) or errors > SLO_ERR (1%): the objective is broken.
A breaking reading only counts if a second step at the same rate also breaks (one noisy reading is ignored, as
in phase 1). The search for a count stops at its slo_limit; the next count starts at this count's safe rate.
CPU per pod is recorded too, only for the HPA target (the native baseline's knob is CPU).

  python 5-ml-training/capacity_discovery.py            (~70-90 min; detector OFF, no other traffic)

Writes capacity_discovery_log.csv (every step) and capacity_table.json (per count: max_safe_rps, slo_limit_rps,
the p95 and CPU per pod at the safe rate, and the users that rate stands for at USER_RPS requests/s per user).

Repeated runs (v15, the user: "3 experiments and take the average"):
  python 5-ml-training/capacity_discovery.py --run 2 --warm-start capacity_runs/run1.json
      one run into capacity_runs/run2.json (+ its own step log); each count's ladder starts at the step-grid point
      <= 0.8 x that count's safe rate in the given run (the rates below it were safe in every run so far), so a
      repeat takes ~70 min instead of ~90. The rules are the same.
  python 5-ml-training/capacity_discovery.py --combine capacity_runs/run1.json capacity_runs/run2.json ...
      capacity_table.json = the mean of the runs per count (safe and limit), with every run's values kept.
Topic 8 (12/12, the system up to 8 pods): --pods 6,7,8 measures only those counts, and --stem names the run's files
(capacity_runs/<stem>.json and <stem>_log.csv), so the 1-5 runs and capacity_table.json are not touched:
  python 5-ml-training/capacity_discovery.py --run 1 --pods 6,7,8 --stem p678_run1 --warm-start capacity_runs/p678_seed.json
"""
import argparse
import json
import statistics
import time
from datetime import datetime
from pathlib import Path

import pandas as pd

from k6_driver import make_token_pool, nfr_metrics, restart_and_wait, run_k6

HERE = Path(__file__).resolve().parent
LOG_CSV = HERE / "capacity_discovery_log.csv"
CAPACITY_JSON = HERE / "capacity_table.json"
RUN_LOG = HERE / "runs" / f"capacity_{datetime.now():%Y%m%d_%H%M}.k6.log"

RUNS_DIR = HERE / "capacity_runs"
REPLICA_RANGE = list(range(1, nfr_metrics.MAX_PODS + 1))
# The objectives and the safe level, from the one place they are defined (3-ai-agent/nfr_metrics.py, since v10).
SAFE_P95, SLO_P95 = nfr_metrics.SAFE_P95, nfr_metrics.NFR_P95
SAFE_ERR, SLO_ERR = nfr_metrics.SAFE_ERRORS, nfr_metrics.NFR_ERRORS
STEP_S = 90
IDLE_AFTER_SCALE_S = 60
# Ladder: set from the endpoint costs (endpoint_costs.py, 2026-10-22): see START_RPS / STEP_RPS below.
# v15: 750m pods, so v14's ladder (30 rps, +5 per pod per step, for 1-core pods) scaled by 0.75.
START_RPS = 22.5          # first rate for 1 pod
STEP_RPS = 3.75           # per pod: the step grows with the replica count
WARM_START = 0.8          # repeated runs: start at the grid point <= 0.8 x the safe rate of an earlier run
MAX_RPS_PER_POD = 400.0   # safety stop
USER_RPS = 0.2            # one active user = one request every 5 s (to state the capacity in users)


def step(rate, rows, replicas):
    started = time.time()
    k6 = run_k6("constant_rate.js", {"RATE": f"{rate:.1f}", "DURATION": f"{STEP_S}s"}, RUN_LOG)
    reading = nfr_metrics.fetch_reading(at=started + STEP_S - 1) or {}
    row = {"time": datetime.now().strftime("%H:%M:%S"), "replicas": replicas, "rate": rate, **reading, **k6}
    rows.append(row)
    pd.DataFrame(rows).to_csv(LOG_CSV, index=False)
    p95, err = reading.get("latency_p95", float("inf")), reading.get("error_rate", 1.0)
    print(f"  {replicas} pod(s) {rate:6.1f} rps -> got {reading.get('throughput', 0):6.1f}, p95 {p95:.3f} s, "
          f"errors {100 * err:.2f}%, CPU/pod {reading.get('avg_cpu_per_pod') or 0:.2f}, "
          f"k6 dropped {k6.get('k6_dropped', '?')}", flush=True)
    return row, p95, err


def discover(replicas, start, rows):
    print(f"\n=== {replicas} pod(s): fresh pods, ladder from {start:.1f} rps ===", flush=True)
    restart_and_wait(replicas)
    time.sleep(IDLE_AFTER_SCALE_S)
    safe_ok = lambda p95, err: p95 <= SAFE_P95 and err <= SAFE_ERR
    rate, safe_row, broken, limit = start, None, False, None
    while rate <= MAX_RPS_PER_POD * replicas:
        row, p95, err = step(rate, rows, replicas)
        if not safe_ok(p95, err):
            row, p95, err = step(rate, rows, replicas)          # a break counts only if a second step confirms it
        if safe_ok(p95, err):
            if not broken:
                safe_row = row                                   # safe = the highest good rate before the first break
        else:
            broken = True
            if p95 > SLO_P95 or err > SLO_ERR:
                limit = rate
                break
        rate = round(rate + STEP_RPS * replicas, 1)
    safe = safe_row["rate"] if safe_row else None
    return {
        "max_safe_rps": safe,
        "slo_limit_rps": limit,
        "p95_at_safe": round(safe_row["latency_p95"], 3) if safe_row else None,
        "cpu_per_pod_at_safe": round(safe_row.get("avg_cpu_per_pod") or 0, 3) if safe_row else None,
        "users_at_safe": round(safe / USER_RPS) if safe else None,
    }


def warm_start(replicas, earlier):
    """The step-grid point <= WARM_START x the safe rate of this count in an earlier run (None: start as usual)."""
    safe = (earlier.get(str(replicas)) or {}).get("max_safe_rps")
    if not safe:
        return None
    step = STEP_RPS * replicas
    return round(int(WARM_START * safe / step) * step, 1)


def combine(paths):
    """capacity_table.json = the mean of the runs per count; each run's values are kept."""
    runs = [json.loads(Path(p).read_text()) for p in paths]
    table = {}
    for n in sorted({int(k) for run in runs for k in run}):
        rows = [run[str(n)] for run in runs if run.get(str(n), {}).get("max_safe_rps")]
        mean = lambda key: round(statistics.mean(r[key] for r in rows if r.get(key) is not None), 3) \
            if any(r.get(key) is not None for r in rows) else None
        safe = round(statistics.mean(r["max_safe_rps"] for r in rows), 1)
        table[str(n)] = {
            "max_safe_rps": safe,
            "slo_limit_rps": round(mean("slo_limit_rps"), 1) if mean("slo_limit_rps") else None,
            "p95_at_safe": mean("p95_at_safe"),
            "cpu_per_pod_at_safe": mean("cpu_per_pod_at_safe"),
            "users_at_safe": round(safe / USER_RPS),
            "runs": {"max_safe_rps": [r["max_safe_rps"] for r in rows],
                     "slo_limit_rps": [r.get("slo_limit_rps") for r in rows], "files": [str(p) for p in paths]},
        }
    CAPACITY_JSON.write_text(json.dumps(table, indent=2))
    print(json.dumps(table, indent=2))


def main():
    global LOG_CSV, CAPACITY_JSON, RUN_LOG
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--run", type=int, help="a repeated run: write capacity_runs/run<N>.json, not capacity_table.json")
    parser.add_argument("--warm-start", help="an earlier run's table: start each ladder near its safe rate")
    parser.add_argument("--combine", nargs="+", help="run tables to average into capacity_table.json")
    parser.add_argument("--pods", help="comma-separated pod counts (default 1..MAX_PODS)")
    parser.add_argument("--stem", help="with --run: the run's file name stem (default run<N>)")
    args = parser.parse_args()
    replica_range = [int(x) for x in args.pods.split(",")] if args.pods else REPLICA_RANGE
    if args.combine:
        combine(args.combine)
        return
    if args.run:
        RUNS_DIR.mkdir(exist_ok=True)
        stem = args.stem or f"run{args.run}"
        LOG_CSV = RUNS_DIR / f"{stem}_log.csv"
        CAPACITY_JSON = RUNS_DIR / f"{stem}.json"
        if CAPACITY_JSON.exists():
            raise SystemExit(f"{CAPACITY_JSON} exists; not overwriting")
        RUN_LOG = HERE / "runs" / f"capacity_run{args.run}_{datetime.now():%Y%m%d_%H%M}.k6.log"
    earlier = json.loads(Path(args.warm_start).read_text()) if args.warm_start else {}
    RUN_LOG.parent.mkdir(exist_ok=True)
    make_token_pool()
    rows, table = [], {}
    start = START_RPS
    for replicas in replica_range:
        start = warm_start(replicas, earlier) or start
        table[replicas] = discover(replicas, start, rows)
        print(f"--> {replicas} pod(s): {table[replicas]}", flush=True)
        CAPACITY_JSON.write_text(json.dumps({str(k): v for k, v in table.items()}, indent=2))
        if table[replicas]["max_safe_rps"]:
            start = table[replicas]["max_safe_rps"]
    restart_and_wait(1)
    print("\nCapacity table:", json.dumps(table, indent=2))


if __name__ == "__main__":
    main()
