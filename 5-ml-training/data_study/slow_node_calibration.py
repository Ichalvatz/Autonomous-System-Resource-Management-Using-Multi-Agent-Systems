#!/usr/bin/env python3
"""
A50 (2026-12-17): the calibration of v17's slow node (4-load-testing/slow_node.sh: a noisy neighbour next to the kind
node, THREADS busy loops at a CPU weight W against the node's 100) before its scenario. The rule is in
design_decisions.md A50, written before the measurement.

The load is 120 rps of the mix (constant_rate.js): the 1-8 health model (p025_8pods) calls 3 pods healthy for it (band
89.3-172.7) and 4 not (band 145.7-228.2), so an agent's scale to 4 or 5 would be undone by the model, and only a hold
keeps it. For each weight W in WEIGHTS (0 = no neighbour) and each N in PODS: fresh pods (restart), all ready, 30 s idle,
then one 90 s step at 120 rps measured as a ladder step of A44 (latency_curve.step: three ingress readings at +60 / +75 /
+89 s, k6, the power source), and at +89 the CPU per request of the deployment and the pods' event-loop lag p99. Then a
control cell (3 pods, no neighbour) and the confirmation of the rule's choice (A50).

No LLM; the detector must be off and no HPA / ScaledObject may exist.
  python3 5-ml-training/data_study/slow_node_calibration.py --run 1    -> data_study/slow_node/calib1.csv and the report
  python3 5-ml-training/data_study/slow_node_calibration.py --report   -> data_study/slow_node_calibration.md
  python3 5-ml-training/data_study/slow_node_calibration.py --trial 1 [--cells 0:3,100:3,100:5,200:3,200:5]
      -> data_study/slow_node/trial1.csv: a few cells to see the mechanism work, also on battery (the user, 17/12:
         "start now, on battery, a few trial ones"); outside the rule, never in the report
"""
import argparse
import csv
import os
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import latency_curve as lc  # noqa: E402  (step, power, preflight, the k6 driver and nfr_metrics)

REPO = HERE.parent.parent
SLOW_NODE = REPO / "4-load-testing" / "slow_node.sh"
OUT = HERE / "slow_node"
REPORT = HERE / "slow_node_calibration.md"
RATE = 120.0
WEIGHTS = (0, 25, 50, 100, 200)
PODS = (3, 4, 5)
MODEL_COUNT = 3
IDLE_S = 30
SLEPT_MAX_S = 2.0       # a cell during which the Mac slept is no measurement (trial 1, 17/12: the lid closed at 12:58)
SAFE_P95, SAFE_ERR = lc.nfr_metrics.SAFE_P95, lc.nfr_metrics.SAFE_ERRORS
_POD = 'namespace="default", pod=~"aiops-backend-deployment-.*"'
EXTRA = {
    "cpu_cores": f'sum(rate(container_cpu_usage_seconds_total{{{_POD}, container!=""}}[1m]))',
    "backend_rps": 'sum(rate(http_requests_total{app="aiops-backend"}[1m]))',
    "lag_p99_max": f'max(nodejs_eventloop_lag_p99_seconds{{{_POD}}})',
    "throttled": (f'sum(increase(container_cpu_cfs_throttled_periods_total{{{_POD}, container!=""}}[1m])) / '
                  f'sum(increase(container_cpu_cfs_periods_total{{{_POD}, container!=""}}[1m]))'),
}


def neighbour(weight):
    args = ["stop"] if weight == 0 else ["start", str(weight)]
    out = subprocess.run([str(SLOW_NODE), *args], capture_output=True, text=True)
    print(f"  {out.stdout.strip() or out.stderr.strip()}", flush=True)


def stay_awake():
    """No idle sleep while this runs (a closed lid on battery still sleeps: slept_s)."""
    subprocess.Popen(["caffeinate", "-dimsu", "-w", str(os.getpid())])


def slept_s(wall0, mono0):
    """Seconds the Mac slept since (time.time(), time.monotonic()): on macOS the monotonic clock stops in sleep."""
    return (time.time() - wall0) - (time.monotonic() - mono0)


def cell(run, weight, pods, k6_log, phase):
    lc.wait_for_ac()
    clock = time.time(), time.monotonic()
    if not lc.restart_and_wait(pods):
        print("  pods not ready in time; going on", flush=True)
    time.sleep(IDLE_S)
    started = time.time()
    row = lc.step(run, pods, None, RATE, k6_log)
    for name, promql in EXTRA.items():
        try:
            row[name] = lc.nfr_metrics._query(promql, started + lc.READ_AT[-1])
        except Exception:
            row[name] = None
    if row.get("cpu_cores") and row.get("backend_rps"):
        row["cpu_per_request_ms"] = 1000 * row["cpu_cores"] / row["backend_rps"]
    asleep = slept_s(*clock)
    row.update(weight=weight, phase=phase, slept_s=round(asleep, 1),
               verdict="slept" if asleep > SLEPT_MAX_S else verdict(row))
    print(f"  W {weight:>3}, {pods} pods: p95 {fmt(row, 'p95')} s, errors {fmt(row, 'err', 100)} %, CPU/request "
          f"{row.get('cpu_per_request_ms') or float('nan'):.1f} ms, lag p99 {row.get('lag_p99_max') or float('nan'):.3f}"
          f" s -> {row['verdict']} ({row['power']})", flush=True)
    return row


def fmt(row, key, scale=1):
    return " / ".join("-" if row.get(f"{key}_{t}") is None else f"{scale * row[f'{key}_{t}']:.3f}" for t in lc.READ_AT)


def verdict(row):
    """A50: breaks if any of the three readings is above the NFR; holds if all three are within the safe level."""
    p95 = [row.get(f"p95_{t}") for t in lc.READ_AT]
    err = [row.get(f"err_{t}") or 0.0 for t in lc.READ_AT]
    if any(p is None for p in p95):
        return "missing"
    if any(p > lc.NFR_P95 for p in p95) or any(e > lc.NFR_ERR for e in err):
        return "breaks"
    if all(p <= SAFE_P95 for p in p95) and all(e <= SAFE_ERR for e in err):
        return "holds"
    return "between"


def choice(rows):
    """A50: the weakest weight at which the model's 3 pods break and some count of PODS holds; N* = the smallest."""
    first = [r for r in rows if r["phase"] == "pass1"]
    for w in WEIGHTS[1:]:
        at = {int(r["pods"]): r["verdict"] for r in first if int(r["weight"]) == w}
        holding = [n for n in PODS if n > MODEL_COUNT and at.get(n) == "holds"]
        if at.get(MODEL_COUNT) == "breaks" and holding:
            yield w, min(holding)


def save(rows, path):
    keys = list(dict.fromkeys(k for r in rows for k in r))
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=keys)
        w.writeheader()
        w.writerows(rows)


def measure(run):
    lc.preflight()
    OUT.mkdir(exist_ok=True)
    path = OUT / f"calib{run}.csv"
    if path.exists():
        path.rename(path.with_name(f"calib{run}.{datetime.now():%Y%m%d_%H%M%S}.csv"))
    k6_log = lc.ML / "runs" / f"slow_node_calib{run}_{datetime.now():%Y%m%d_%H%M}.k6.log"
    stay_awake()
    lc.make_token_pool()
    rows = []
    try:
        for w in WEIGHTS:
            print(f"\n=== neighbour weight {w} ===", flush=True)
            neighbour(w)
            for n in PODS:
                rows.append(cell(run, w, n, k6_log, "pass1"))
                save(rows, path)
        print("\n=== control: 3 pods, no neighbour ===", flush=True)
        neighbour(0)
        rows.append(cell(run, 0, MODEL_COUNT, k6_log, "control"))
        save(rows, path)
        for w, need in choice(rows):
            print(f"\n=== confirmation: weight {w}, {MODEL_COUNT} and {need} pods ===", flush=True)
            neighbour(w)
            again = [cell(run, w, n, k6_log, f"confirm{w}") for n in (MODEL_COUNT, need)]
            rows += again
            save(rows, path)
            if again[0]["verdict"] == "breaks" and again[1]["verdict"] == "holds":
                print(f"\nconfirmed: weight {w}, the model's {MODEL_COUNT} pods break, {need} pods hold", flush=True)
                break
            print(f"not confirmed at weight {w}: the next one that met the rule", flush=True)
        else:
            print("\nno weight met the rule and its confirmation", flush=True)
    finally:
        neighbour(0)
        lc.scale(1)
    report()


def report():
    files = sorted(OUT.glob("calib*.csv"))
    files = [f for f in files if f.stem[5:].isdigit()]
    lines = ["# The slow node's calibration (A50)", "",
             f"Made by `slow_node_calibration.py --report` on {datetime.now():%Y-%m-%d %H:%M}. The rule: "
             "`design_decisions.md` A50, written before the measurement. 120 rps of the mix; the 1-8 model's count is "
             "3; a cell breaks when any of its three ingress readings (+60 / +75 / +89 s of a 90 s step) is above the "
             "NFR, and holds when all three are within the safe level.", ""]
    for f in files:
        rows = list(csv.DictReader(open(f)))
        for r in rows:
            for k in list(r):
                try:
                    r[k] = float(r[k]) if r[k] not in ("", None) and k not in ("verdict", "phase", "power", "time") else r[k]
                except ValueError:
                    pass
        lines += [f"## {f.name}", "", "| phase | weight | pods | p95 +60 / +75 / +89 (s) | errors (%) | CPU per request (ms) | "
                  "lag p99 max (s) | throttled | k6 p95 (s) | power | verdict |", "|---|---|---|---|---|---|---|---|---|---|---|"]
        for r in rows:
            num = lambda k, d=3, s=1: "-" if r.get(k) in ("", None) else f"{s * float(r[k]):.{d}f}"
            lines.append(f"| {r['phase']} | {num('weight', 0)} | {num('pods', 0)} | {fmt(r, 'p95')} | {fmt(r, 'err', 100)} | "
                         f"{num('cpu_per_request_ms', 1)} | {num('lag_p99_max')} | {num('throttled', 2)} | "
                         f"{num('k6_p95')} | {r['power']} | {r['verdict']} |")
        chosen = list(choice(rows))
        confirmed = None
        for w, need in chosen:
            again = [r for r in rows if r["phase"] == f"confirm{int(w)}"]
            if len(again) == 2 and again[0]["verdict"] == "breaks" and again[1]["verdict"] == "holds":
                confirmed = (int(w), int(need))
                break
        control = [r for r in rows if r["phase"] == "control"]
        base = [r for r in rows if r["phase"] == "pass1" and int(r["weight"]) == 0 and int(r["pods"]) == MODEL_COUNT]
        valid = all(r["verdict"] == "holds" for r in base + control)
        lines += ["", f"- Without the neighbour, 3 pods hold (first and control cell): {'yes' if valid else 'NO: invalid'}.",
                  f"- Weights that met the rule in the first pass (weight, N*): {chosen or 'none'}.",
                  f"- Confirmed: {f'weight {confirmed[0]}, N* = {confirmed[1]}' if confirmed else 'none'}.", ""]
    REPORT.write_text("\n".join(lines) + "\n")
    print(f"wrote {REPORT}")


def trial(run, cells):
    """A few (weight, pods) cells, on battery too: a look at the mechanism, not the calibration."""
    lc.preflight()
    OUT.mkdir(exist_ok=True)
    path = OUT / f"trial{run}.csv"
    k6_log = lc.ML / "runs" / f"slow_node_trial{run}_{datetime.now():%Y%m%d_%H%M}.k6.log"
    lc.make_token_pool()
    lc.wait_for_ac = lambda: None
    stay_awake()
    rows, current = [], None
    try:
        for w, n in cells:
            if w != current:
                print(f"\n=== neighbour weight {w} ===", flush=True)
                neighbour(w)
                current = w
            rows.append(cell(run, w, n, k6_log, "trial"))
            save(rows, path)
    finally:
        neighbour(0)
        lc.scale(1)
    print(f"wrote {path}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", type=int)
    ap.add_argument("--trial", type=int)
    ap.add_argument("--cells", default="0:3,100:3,100:5,200:3,200:5")
    ap.add_argument("--report", action="store_true")
    a = ap.parse_args()
    if a.report:
        report()
    elif a.trial:
        trial(a.trial, [tuple(int(x) for x in c.split(":")) for c in a.cells.split(",")])
    elif a.run:
        measure(a.run)
    else:
        ap.print_help()
