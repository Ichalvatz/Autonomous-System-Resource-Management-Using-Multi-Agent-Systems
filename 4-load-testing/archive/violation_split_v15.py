"""
Where the normal-load NFR violation of the v15 runs comes from (2026-11-27, after campaign-v15-2026-11-26).

For every 10 s reading of a valid v15 normal-load run (campaign-v15-*, labels without INVALID) with p95 > 0.35 s or
errors > 1% (the same test as evaluate_run.py's nfr_violation_s), it records:
  - the class, from the run's series.json and the capacity table:
      over_capacity        the load is above the measured safe rate of the ready pods (a scale-up still to come);
      after_change         the pods are enough, and the desired pod count changed in the last 60 s;
      capacity_enough      the pods are enough and no change in the last 60 s;
  - the backend's own p95 (all pods, http_request_duration_seconds, 1 m, from Prometheus, which keeps 10 days): whether
    the backend was slow too, or only the ingress.
Output: violation_split_v15.md next to this script. Run from the repo root:
  .venv/bin/python3 4-load-testing/archive/violation_split_v15.py
"""
import json
import os
from datetime import datetime

import pandas as pd
import requests

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
PROM = "http://prometheus.aiops/api/v1/query_range"
BACKEND_P95 = ('histogram_quantile(0.95, sum by (le) (rate(http_request_duration_seconds_bucket{app="aiops-backend"}'
               '[1m])))')
CHANGE_S = 60


def backend_p95(start, end):
    r = requests.get(PROM, params={"query": BACKEND_P95, "start": int(start), "end": int(end), "step": 10}, timeout=60)
    r.raise_for_status()
    res = r.json()["data"]["result"]
    return {int(t): float(v) for t, v in (res[0]["values"] if res else []) if v != "NaN"}


def near(series, t):
    for dt in range(10):
        if t - dt in series:
            return series[t - dt]
    return None


def capacity_safe():
    cap = json.load(open(os.path.join(ROOT, "5-ml-training", "capacity_table.json")))
    return {int(k): v["max_safe_rps"] for k, v in cap.items()}


def split_run(r, safe):
    """One results_nfr.csv row (dict) -> the seconds of each class, and up to 3 examples of 'capacity enough'."""
    s = json.load(open(os.path.join(ROOT, r["run_dir"], "series.json")))
    p95, err, rps = s["latency_p95"], s["error_rate"], s["throughput"]
    ready, desired = s["ready_replicas"], s["replicas"]
    start = datetime.strptime(r["start"], "%Y-%m-%d %H:%M:%S").timestamp()
    end = datetime.strptime(r["end"], "%Y-%m-%d %H:%M:%S").timestamp()
    be = backend_p95(start, end)
    # model_s (A37 rule 5): over capacity or after a change, with the backend's own p95 > 0.25 s at that reading
    out = {"over_capacity": 0, "after_change": 0, "capacity_enough": 0, "backend_p95_over_0.25": 0, "model_s": 0}
    examples, last_change, prev = [], -1e12, None
    for t in sorted(int(k) for k in p95):
        n = desired.get(str(t))
        if prev is not None and n != prev:
            last_change = t
        prev = n
        if not start <= t <= end or not ((p95[str(t)] or 0) > 0.35 or (err.get(str(t)) or 0) > 0.01):
            continue
        pods, load = int(ready.get(str(t)) or 0), rps[str(t)]
        b = near(be, t)
        slow_backend = b is not None and b > 0.25
        if pods == 0 or load > safe.get(pods, float("inf")):
            out["over_capacity"] += 10
            out["model_s"] += 10 * slow_backend
        elif t - last_change <= CHANGE_S:
            out["after_change"] += 10
            out["model_s"] += 10 * slow_backend
        else:
            out["capacity_enough"] += 10
            examples.append(f"{datetime.fromtimestamp(t):%H:%M:%S} {pods} pods {load:.0f} rps {p95[str(t)]:.2f} s")
        if slow_backend:
            out["backend_p95_over_0.25"] += 10
    return out, examples


def main():
    safe = capacity_safe()
    d = pd.read_csv(os.path.join(ROOT, "4-load-testing", "results_nfr.csv"))
    d = d[d["notes"].astype(str).str.startswith("campaign-v15") & ~d["label"].astype(str).str.contains("INVALID")]
    rows = []
    for r in d.to_dict("records"):
        out, examples = split_run(r, safe)
        rows.append({"run": os.path.basename(r["run_dir"]), "method": r["label"], "start": r["start"][5:16],
                     "violation_s": r["nfr_violation_s"], **out, "examples": "; ".join(examples[:3])})
    t = pd.DataFrame(rows)
    lines = ["# Where the normal-load NFR violation of the v15 runs comes from",
             "",
             f"Generated {datetime.now():%Y-%m-%d %H:%M} by `violation_split_v15.py`. Valid runs of campaign-v15-* "
             "(no INVALID label). Each violating 10 s reading: over_capacity = load above the measured safe rate of the "
             f"ready pods; after_change = pods enough, desired count changed in the last {CHANGE_S} s; capacity_enough "
             "= pods enough, no recent change. backend_p95_over_0.25 = the backend's own p95 (all pods) above the safe "
             "level at that reading.",
             "",
             "| Run | Method | Start | Violation (s) | over capacity | after a change | capacity enough | backend p95 > 0.25 s "
             "| Examples (capacity enough) |",
             "|---|---|---|---|---|---|---|---|---|"]
    for r in rows:
        lines.append(f"| {r['run']} | {r['method']} | {r['start']} | {r['violation_s']} | {r['over_capacity']} | "
                     f"{r['after_change']} | {r['capacity_enough']} | {r['backend_p95_over_0.25']} | {r['examples']} |")
    lines.append("")
    for m, g in t.groupby("method"):
        lines.append(f"- {m}: {len(g)} runs, violation {g['violation_s'].sum()} s = over capacity "
                     f"{g['over_capacity'].sum()} + after a change {g['after_change'].sum()} + capacity enough "
                     f"{g['capacity_enough'].sum()}; backend p95 > 0.25 s in {g['backend_p95_over_0.25'].sum()} s")
    open(os.path.join(HERE, "violation_split_v15.md"), "w").write("\n".join(lines) + "\n")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
