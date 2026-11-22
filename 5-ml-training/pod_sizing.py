#!/usr/bin/env python3
"""
Pod sizing (2026-11-22, after the supervisors' meeting of 2026-11-20): which CPU size per backend pod?

With 1-core pods the laptop (~315 rps in all: k6, ingress and pods share its 8 cores) fits 3-4 pod counts. Smaller
pods give more counts, but below some size the CFS quota (the CPU limit per 100 ms period) starts to cut single
requests: a login costs ~71 ms CPU, so it fits one period at 1 core or 750m and not at 500m or less.

Two modes, both with the request mix of the experiments (k6/lib/mix.js) at fixed arrival rates (open model), and the
ladder rules of capacity_discovery.py (90 s steps; safe = the highest rate with p95 <= 0.25 s and errors <= 0.1%
before the first break; a break counts only if a second step at the same rate confirms it; stop at p95 > 0.35 s or
errors > 1%):

  screen  one pod per size: a floor step at 5 rps, then the ladder from 30 x size, step 5 x size rps
          python 5-ml-training/pod_sizing.py screen --sizes 1000m,750m,500m,250m
  scale   one size, 1..N pods, each count's ladder from the safe rate of the count before (as capacity_discovery.py),
          until a count adds less than 5% over the one before (the laptop's ceiling) or N
          python 5-ml-training/pod_sizing.py scale --size 500m --max-pods 8

Per step, besides the ingress reading (nfr_metrics.py): the share of CFS periods throttled, the backend's own handler
p95, the event-loop lag (max p99 over pods), the largest pod's memory, k6's own p95 and dropped iterations, the power.
Every step waits for AC power and is repeated if the power dropped during it.

Detector OFF and no other traffic. The live deployment is patched (`kubectl set resources`), never the YAML; at the
end (also on Ctrl+C / SIGTERM) it is put back as in 2-target-app/backend-deployment.yaml: 1 core, 1Gi, 1 pod.
In scale mode the memory REQUEST is 256Mi (a pod uses ~110 MiB; 8 x 1Gi would not fit Docker's 7.75 GiB); the
limit stays 1Gi, so nothing changes for the pod itself.

Writes pod_sizing/<mode>_<time>_steps.csv (every step) and pod_sizing/<mode>_<time>_summary.json (per size / count).
"""
import argparse
import json
import signal
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

import pandas as pd

from k6_driver import DEPLOYMENT, make_token_pool, nfr_metrics, restart_and_wait, run_k6

HERE = Path(__file__).resolve().parent
OUT = HERE / "pod_sizing"
CONTAINER = "aiops-backend-container"

SAFE_P95, SLO_P95 = nfr_metrics.SAFE_P95, nfr_metrics.NFR_P95
SAFE_ERR, SLO_ERR = nfr_metrics.SAFE_ERRORS, nfr_metrics.NFR_ERRORS
STEP_S = 90
IDLE_AFTER_SCALE_S = 60
FLOOR_RPS = 5.0
START_PER_CORE = 30.0      # capacity_discovery.py's 1-pod ladder (30 rps, +5 per step), scaled by the size
STEP_PER_CORE = 5.0
MAX_TOTAL_RPS = 350.0      # the laptop collapses above ~315-335 rps (capacity_discovery of 2026-10-23)
CEILING_GAIN = 0.05        # scale mode: a count that adds less than 5% over the one before = the laptop's ceiling
REFERENCE_CPU, REFERENCE_MEMORY = "1", "1Gi"   # 2-target-app/backend-deployment.yaml

_POD = 'namespace="default", pod=~"aiops-backend-deployment-.*"'
EXTRA = {
    "throttled": (f'sum(increase(container_cpu_cfs_throttled_periods_total{{{_POD}, container!=""}}[1m]))'
                  f' / sum(increase(container_cpu_cfs_periods_total{{{_POD}, container!=""}}[1m]))'),
    "backend_p95": ('histogram_quantile(0.95, sum by (le) '
                    '(rate(http_request_duration_seconds_bucket{app="aiops-backend"}[1m])))'),
    "lag_p99_max": f'max(nodejs_eventloop_lag_p99_seconds{{{_POD}}})',
    "memory_max_mib": f'max(container_memory_working_set_bytes{{{_POD}, container!=""}}) / 1048576',
}


def cores(size):
    """'500m' -> 0.5, '1' -> 1.0"""
    return float(size[:-1]) / 1000 if size.endswith("m") else float(size)


def on_ac():
    out = subprocess.run(["pmset", "-g", "batt"], capture_output=True, text=True).stdout
    return not out or "AC Power" in out.splitlines()[0]


def wait_for_ac():
    if on_ac():
        return
    print(f"{datetime.now():%H:%M:%S} on battery: waiting for AC power ...", flush=True)
    while not on_ac():
        time.sleep(30)
    print(f"{datetime.now():%H:%M:%S} AC power back; settling 60 s", flush=True)
    time.sleep(60)


def set_size(cpu, memory_request):
    subprocess.run(["kubectl", "set", "resources", f"deployment/{DEPLOYMENT}", "-c", CONTAINER,
                    f"--requests=cpu={cpu},memory={memory_request}", f"--limits=cpu={cpu},memory=1Gi"],
                   check=True, capture_output=True)


def fresh_pods(cpu, memory_request, replicas):
    wait_for_ac()
    set_size(cpu, memory_request)
    if not restart_and_wait(replicas):
        raise RuntimeError(f"{replicas} pod(s) of {cpu} not ready")
    time.sleep(IDLE_AFTER_SCALE_S)


class Run:
    def __init__(self, mode):
        OUT.mkdir(exist_ok=True)
        (HERE / "runs").mkdir(exist_ok=True)
        stamp = f"{mode}_{datetime.now():%Y%m%d_%H%M}"
        self.steps_csv = OUT / f"{stamp}_steps.csv"
        self.summary_json = OUT / f"{stamp}_summary.json"
        self.k6_log = HERE / "runs" / f"pod_sizing_{stamp}.k6.log"
        self.rows, self.summary = [], {}

    def step(self, size, replicas, rate, phase):
        while True:
            wait_for_ac()
            started = time.time()
            k6 = run_k6("constant_rate.js", {"RATE": f"{rate:.1f}", "DURATION": f"{STEP_S}s"}, self.k6_log)
            if on_ac():
                break
            print("  the power dropped during the step: repeating it", flush=True)
        at = started + STEP_S - 1
        reading = nfr_metrics.fetch_reading(at=at) or {}
        extra = {}
        for name, promql in EXTRA.items():
            try:
                extra[name] = nfr_metrics._query(promql, at)
            except Exception:  # noqa: BLE001  (a diagnostic only)
                extra[name] = None
        row = {"time": datetime.now().strftime("%H:%M:%S"), "size": size, "replicas": replicas, "phase": phase,
               "rate": rate, **reading, **extra, **k6}
        self.rows.append(row)
        pd.DataFrame(self.rows).to_csv(self.steps_csv, index=False)
        p95, err = reading.get("latency_p95", float("inf")), reading.get("error_rate", 1.0)
        fmt = lambda v, f: f.format(v) if v is not None else "?"
        print(f"  {size} x{replicas} {rate:6.1f} rps -> got {reading.get('throughput', 0):6.1f}, p95 {p95:.3f} s "
              f"(handler {fmt(extra['backend_p95'], '{:.3f}')}), errors {100 * err:.2f}%, "
              f"CPU/pod {reading.get('avg_cpu_per_pod') or 0:.2f}, throttled {fmt(extra['throttled'], '{:.0%}')}, "
              f"lag {fmt(extra['lag_p99_max'], '{:.3f}')} s, k6 dropped {k6.get('k6_dropped', '?')}", flush=True)
        return row, p95, err

    def ladder(self, size, replicas, start):
        """capacity_discovery.discover's rules, with the step scaled by the size."""
        safe_ok = lambda p95, err: p95 <= SAFE_P95 and err <= SAFE_ERR
        step_rps = round(STEP_PER_CORE * cores(size) * replicas, 2)
        rate, safe_row, broken, limit = start, None, False, None
        while rate <= MAX_TOTAL_RPS:
            row, p95, err = self.step(size, replicas, rate, "ladder")
            if not safe_ok(p95, err):
                row, p95, err = self.step(size, replicas, rate, "ladder")
            if safe_ok(p95, err):
                if not broken:
                    safe_row = row
            else:
                broken = True
                if p95 > SLO_P95 or err > SLO_ERR:
                    limit = rate
                    break
            rate = round(rate + step_rps, 1)
        get = lambda key: round(safe_row[key], 3) if safe_row and safe_row.get(key) is not None else None
        return {
            "max_safe_rps": safe_row["rate"] if safe_row else None,
            "slo_limit_rps": limit,
            "p95_at_safe": get("latency_p95"),
            "handler_p95_at_safe": get("backend_p95"),
            "cpu_per_pod_at_safe": get("avg_cpu_per_pod"),
            "throttled_at_safe": get("throttled"),
            "lag_at_safe": get("lag_p99_max"),
        }

    def save(self, key, value):
        self.summary[key] = value
        self.summary_json.write_text(json.dumps(self.summary, indent=2))
        print(f"--> {key}: {value}", flush=True)


def screen(sizes):
    run = Run("screen")
    for size in sizes:
        print(f"\n=== {size}, 1 pod ===", flush=True)
        fresh_pods(size, REFERENCE_MEMORY, 1)
        floor, _, _ = run.step(size, 1, FLOOR_RPS, "floor")
        result = run.ladder(size, 1, round(START_PER_CORE * cores(size), 1))
        result.update({
            "cores": cores(size),
            "floor_p95": floor.get("latency_p95"), "floor_handler_p95": floor.get("backend_p95"),
            "floor_throttled": floor.get("throttled"),
            "safe_rps_per_core": round(result["max_safe_rps"] / cores(size), 1) if result["max_safe_rps"] else None,
        })
        run.save(size, result)


def scale(size, max_pods):
    run = Run(f"scale_{size}")
    start = round(START_PER_CORE * cores(size), 1)
    previous = None
    for replicas in range(1, max_pods + 1):
        print(f"\n=== {size}, {replicas} pod(s), ladder from {start} rps ===", flush=True)
        fresh_pods(size, "256Mi", replicas)
        result = run.ladder(size, replicas, start)
        run.save(str(replicas), result)
        safe = result["max_safe_rps"]
        if not safe:
            break
        if previous and safe < previous * (1 + CEILING_GAIN):
            print(f"{replicas} pods add less than {CEILING_GAIN:.0%} over {replicas - 1}: the laptop's ceiling",
                  flush=True)
            break
        previous, start = safe, safe


def restore():
    print(f"\n{datetime.now():%H:%M:%S} restoring the deployment: {REFERENCE_CPU} core, {REFERENCE_MEMORY}, 1 pod",
          flush=True)
    set_size(REFERENCE_CPU, REFERENCE_MEMORY)
    restart_and_wait(1)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="mode", required=True)
    s = sub.add_parser("screen")
    s.add_argument("--sizes", default="1000m,750m,500m,250m")
    c = sub.add_parser("scale")
    c.add_argument("--size", required=True)
    c.add_argument("--max-pods", type=int, default=8)
    args = parser.parse_args()
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))
    make_token_pool()
    try:
        if args.mode == "screen":
            screen(args.sizes.split(","))
        else:
            scale(args.size, args.max_pods)
    finally:
        restore()


if __name__ == "__main__":
    main()
