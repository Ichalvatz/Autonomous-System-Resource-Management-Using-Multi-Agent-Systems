#!/usr/bin/env python3
"""
Healthy training data, phase 2 (2026-10-22; the 1-pod low end added 2026-11-01, design_decisions.md A31; v15,
2026-11-23: 750m pods, 1..MAX_PODS = 5 pods): the NFR metrics of every replica count across its healthy band.

For each replica count (1..MAX_PODS), fresh pods, then the request mix of the experiments (k6/lib/mix.js) along a
continuous arrival-rate ramp from the bottom of the count's band up to its safe rate (capacity_table.json) and
back down, while a reading of the ingress metrics (nfr_metrics.py, the detector's own queries) is taken every
READING_S seconds. Bands, as in phase 1: 1 pod from LOW_RPS; N pods from OVERLAP x safe(N-1), the anti-flapping
deadband: N-1 scales up above its safe rate, N scales down only below 70% of it. The low end of 1 pod (few
requests per window, noisy p95) is ramped slowly.

The 1-pod low end is held, not ramped (A31): the throughput is a 1-minute rate, so on a ramp it lags the target, and
the ramp's readings of 2026-10-23 start at 3.9 rps (target 6.9) and end at 5.0 rps (target 2.2). With no healthy data
below 3.9 rps the model called 1 pod at 1-3.9 rps an anomaly. So 1 pod also gets a staircase of constant rates,
LOW_END_LEVELS down and back up, each held LOW_END_HOLD_S, with readings only once the 1 m windows hold that level.

  python 5-ml-training/collect_healthy_data.py                (~75 min; detector OFF, no other traffic)
  python 5-ml-training/collect_healthy_data.py --low-end-only (~22 min; appends the 1-pod staircase to the CSV)

Writes baseline_metrics_healthy.csv: one row per reading (time, replicas, segment "ramp" or "low-end hold", direction,
the k6 target rate, the NFR metrics, and CPU per pod for reference only).

The training-data study (2026-11-27, design_decisions.md A37; the supervisors' meeting: repeat the collection, train
~5% below the NFR, better overlap between the bands) collects a superset of the bands, repeated:
  python 5-ml-training/collect_healthy_data.py --run N --starts 1,29.4,81.3,121.5,162.7 --tops 63.7,133.7,192.4,247.4,289.9
      -> data_study/healthy_run<N>.csv: each count's ramp from its start up to its top and back, at the same ramp speed
      as the default collection (the default band is the part between its bottom and its safe rate), so every
      candidate band (safe level, overlap) is a cut of the same readings. The default run is unchanged.
Topic 8 (12/12, up to 8 pods): --pods 6,7,8 collects only those counts (--starts / --tops then follow --pods), --table
adds the capacity of counts not in capacity_table.json (the ramp speed is set from it), --stem names the output
(data_study/<stem>.csv); the 1-pod low end runs only when 1 is among the counts:
  python 5-ml-training/collect_healthy_data.py --run 1 --pods 6,7,8 --table capacity_runs/p678_mean.json \
      --stem healthy_p678_run1 --starts ... --tops ...
"""
import argparse
import json
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

import pandas as pd

from k6_driver import K6_DIR, TOKENS_FILE, make_token_pool, nfr_metrics, restart_and_wait

HERE = Path(__file__).resolve().parent
CAPACITY_JSON = HERE / "capacity_table.json"
OUTPUT_CSV = HERE / "baseline_metrics_healthy.csv"
RUN_LOG = HERE / "runs" / f"collect_{datetime.now():%Y%m%d_%H%M}.k6.log"

REPLICA_RANGE = list(range(1, nfr_metrics.MAX_PODS + 1))
OVERLAP = 0.7
LOW_RPS = 1.0
READING_S = 15
WARMUP_S = 60          # the first 1 m windows still hold the idle time before the ramp
IDLE_AFTER_SCALE_S = 60
LOW_END_LEVELS = [4.0, 3.0, 2.0, 1.5, 1.0]   # rps; 1.0 = LOW_RPS = the detector's MIN_THROUGHPUT_RPS
LOW_END_HOLD_S = 120   # per level: readings from WARMUP_S + 5 s, once the 1 m windows hold only this level


def stages_for(replicas, lo, hi, start=None, top=None):
    """(start rate, [(target, seconds), ...]): up and back down, ~16 min; the 1-pod low end slower. A study run
    (start / top, A37) ramps from start to top at the speed of the default ramp lo -> hi; with start = lo and
    top = hi it is the default ramp."""
    start = lo if start is None else start
    top = hi if top is None else top
    if replicas == 1:
        knee = lo + 0.25 * (hi - lo)
        upper = round(300 * (top - knee) / (hi - knee))
        return start, [(knee, 240), (top, upper), (knee, upper), (start, 240)]
    seconds = round(480 * (top - start) / (hi - lo))
    return start, [(top, seconds), (start, seconds)]


def low_end_stages():
    """(start rate, stages): the 1-pod staircase LOW_END_LEVELS down and back up, each level held LOW_END_HOLD_S."""
    levels = LOW_END_LEVELS + LOW_END_LEVELS[::-1]
    stages = [(levels[0], LOW_END_HOLD_S)]
    for level in levels[1:]:
        stages += [(level, 1), (level, LOW_END_HOLD_S - 1)]
    return levels[0], stages


def target_at(start, stages, t):
    """The k6 target rate t seconds after the ramp started (piecewise linear), and the direction."""
    rate = start
    for target, seconds in stages:
        if t <= seconds:
            return rate + (target - rate) * t / seconds, "up" if target > rate else "down"
        t -= seconds
        rate = target
    return rate, "end"


def run_series(replicas, start_rate, stages, rows, segment, settled, direction_at):
    """k6 ramp_rate.js along the stages; a reading every READING_S s while settled(t) says the 1 m windows show the
    profile at t (seconds since k6 started)."""
    total = sum(s for _, s in stages)
    cmd = ["k6", "run", "--quiet", "-e", f"TOKENS_FILE={TOKENS_FILE}", "-e", f"START={start_rate:.1f}",
           "-e", "STAGES=" + json.dumps([[round(t, 1), f"{s}s"] for t, s in stages]), str(K6_DIR / "ramp_rate.js")]
    with open(RUN_LOG, "a") as log:
        k6 = subprocess.Popen(cmd, stdout=log, stderr=subprocess.STDOUT)
        started = time.time()
        while k6.poll() is None:
            time.sleep(READING_S)
            t = time.time() - started
            if t > total or not settled(t):
                continue
            reading = nfr_metrics.fetch_reading()
            if reading is None:
                print("  (missing metric, skipped)", flush=True)
                continue
            target, _ = target_at(start_rate, stages, t)
            direction = direction_at(t)
            rows.append({"replicas_set": replicas, "segment": segment, "direction": direction,
                         "target_rps": round(target, 2), **reading})
            pd.DataFrame(rows).to_csv(OUTPUT_CSV, index=False)
            print(f"  {reading['timestamp']} {replicas} pod(s) {segment} {direction:4} target {target:6.1f}: "
                  f"{reading['throughput']:6.1f} rps, p95 {reading['latency_p95']:.3f} s, "
                  f"errors {100 * reading['error_rate']:.2f}%", flush=True)


def collect(replicas, lo, hi, rows, start=None, top=None):
    start_rate, stages = stages_for(replicas, lo, hi, start, top)
    print(f"\n=== {replicas} pod(s): band {lo:.1f} -> {hi:.1f} rps; ramp {start_rate:.1f} -> {stages[0 if replicas > 1 else 1][0]:.1f} "
          f"rps and back, {sum(s for _, s in stages)} s ===", flush=True)
    restart_and_wait(replicas)
    time.sleep(IDLE_AFTER_SCALE_S)
    run_series(replicas, start_rate, stages, rows, "ramp", settled=lambda t: t >= WARMUP_S,
               direction_at=lambda t: target_at(start_rate, stages, t)[1])


def collect_low_end(rows):
    print(f"\n=== 1 pod: low end held at {LOW_END_LEVELS} rps and back, {LOW_END_HOLD_S} s each ===", flush=True)
    restart_and_wait(1)
    time.sleep(IDLE_AFTER_SCALE_S)
    start_rate, stages = low_end_stages()
    half = len(LOW_END_LEVELS) * LOW_END_HOLD_S
    run_series(1, start_rate, stages, rows, "low-end hold",
               settled=lambda t: t % LOW_END_HOLD_S >= WARMUP_S + 5,
               direction_at=lambda t: "down" if t < half else "up")


def main():
    global OUTPUT_CSV, RUN_LOG
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--low-end-only", action="store_true")
    parser.add_argument("--run", type=int, help="a study run (A37): write data_study/healthy_run<N>.csv")
    parser.add_argument("--starts", help="per count 1..MAX_PODS, comma-separated: the ramp's start (rps)")
    parser.add_argument("--tops", help="per count 1..MAX_PODS, comma-separated: the ramp's top (rps)")
    parser.add_argument("--pods", help="comma-separated pod counts (default 1..MAX_PODS)")
    parser.add_argument("--table", help="JSON with the max_safe_rps of counts not in capacity_table.json")
    parser.add_argument("--stem", help="with --run: the output's name stem in data_study/ (default healthy_run<N>)")
    args = parser.parse_args()
    replica_range = [int(x) for x in args.pods.split(",")] if args.pods else REPLICA_RANGE
    per_count = lambda s: dict(zip(replica_range, (float(x) for x in s.split(",")))) if s else {}
    starts, tops = per_count(args.starts), per_count(args.tops)
    if args.run:
        (HERE / "data_study").mkdir(exist_ok=True)
        OUTPUT_CSV = HERE / "data_study" / f"{args.stem or f'healthy_run{args.run}'}.csv"
        RUN_LOG = HERE / "runs" / f"collect_study_run{args.run}_{datetime.now():%Y%m%d_%H%M}.k6.log"
        if OUTPUT_CSV.exists():
            sys.exit(f"{OUTPUT_CSV} exists; not overwriting")
    RUN_LOG.parent.mkdir(exist_ok=True)
    print(f"collection started {time.time():.0f} ({datetime.now():%Y-%m-%d %H:%M:%S}) -> {OUTPUT_CSV}", flush=True)
    make_token_pool()
    if args.low_end_only:
        rows = pd.read_csv(OUTPUT_CSV).to_dict("records")
        for r in rows:
            if not isinstance(r.get("segment"), str):
                r["segment"] = "ramp"
        collect_low_end(rows)
    else:
        table = {int(k): v for k, v in json.loads(CAPACITY_JSON.read_text()).items()}
        if args.table:
            table.update({int(k): v for k, v in json.loads(Path(args.table).read_text()).items() if int(k) not in table})
        rows = []
        for replicas in replica_range:
            lo = LOW_RPS if replicas == 1 else OVERLAP * table[replicas - 1]["max_safe_rps"]
            collect(replicas, lo, table[replicas]["max_safe_rps"], rows, starts.get(replicas), tops.get(replicas))
        if 1 in replica_range:
            collect_low_end(rows)
    restart_and_wait(1)
    print(f"\n{len(rows)} readings -> {OUTPUT_CSV}")
    print(f"collection ended {time.time():.0f} ({datetime.now():%Y-%m-%d %H:%M:%S})", flush=True)


if __name__ == "__main__":
    main()
