"""
A36 (2026-11-26): the RAM of the backend pods for the SVM input study, from Prometheus (it keeps 10 days).

RAM is the one input of A36 that no saved file holds. This script stores, every 5 s, the mean working set per backend
pod (MiB; container_memory_working_set_bytes of the backend container, the same metric the agent's get_pod_breakdown
reads), plus the largest pod and the pod count, for:
  - the night of 2026-11-22/23, 21:30 -> 08:00: capacity run 1 (the pod-size scale run), runs 2-3, the healthy data
    collection (02:41 -> 04:32) and the round campaign-v15-2026-11-23;
  - every run of campaign-v15-* with a series.json (incrementally: runs already stored are skipped).
Output: 5-ml-training/svm_inputs/memory_series.json  {window name: {unix second: [mean MiB, max MiB, pods]}}.
Also (2026-11-26, stage B) the TOTAL CPU of the backend pods (cores, 1 m rate, the numerator of nfr_metrics'
avg_cpu_per_pod) for every run window -> cpu_series.json {run: {unix second: cores}}: nfr_metrics divides it by the READY
pods, which is infinite when none is ready (stuck), while the model counts pods as desired (A36: CPU per desired pod).
It only reads Prometheus (a few small range queries): safe while a campaign runs. Run from the repo root:
  nice -n 19 .venv/bin/python3 5-ml-training/svm_inputs/fetch_memory.py
"""
import json
import os
from datetime import datetime

import pandas as pd
import requests

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
OUT = os.path.join(HERE, "memory_series.json")
PROM = "http://prometheus.aiops/api/v1/query_range"
STEP = 5
SEL = 'namespace="default", pod=~"aiops-backend-deployment-.*", container="aiops-backend-container"'
QUERIES = {"mean": f"avg(container_memory_working_set_bytes{{{SEL}}}) / 1048576",
           "max": f"max(container_memory_working_set_bytes{{{SEL}}}) / 1048576",
           "pods": f"count(container_memory_working_set_bytes{{{SEL}}})"}
CPU_OUT = os.path.join(HERE, "cpu_series.json")
CPU_TOTAL = ('sum(rate(container_cpu_usage_seconds_total{namespace="default", pod=~"aiops-backend-deployment-.*", '
             'container!=""}[1m]))')     # = the numerator of nfr_metrics.queries()["avg_cpu_per_pod"]
NIGHT = ("night-2026-11-22", datetime(2026, 11, 22, 21, 30).timestamp(), datetime(2026, 11, 23, 8, 0).timestamp())


def fetch(start, end):
    out = {}
    for name, query in QUERIES.items():
        r = requests.get(PROM, params={"query": query, "start": int(start), "end": int(end), "step": STEP}, timeout=60)
        r.raise_for_status()
        result = r.json()["data"]["result"]
        for t, v in (result[0]["values"] if result else []):
            out.setdefault(str(int(t)), {})[name] = round(float(v), 2)
    return {t: [v.get("mean"), v.get("max"), v.get("pods")] for t, v in sorted(out.items())}


def v15_runs():
    dirs = []
    for f in ("results_nfr", "results_nfr_stuck", "results_nfr_cpuhog"):
        d = pd.read_csv(os.path.join(ROOT, "4-load-testing", f"{f}.csv"))
        d = d[d["notes"].astype(str).str.startswith("campaign-v15")]
        dirs += [os.path.join(ROOT, p) for p in d["run_dir"]]
    return dirs


def main():
    store = json.load(open(OUT)) if os.path.exists(OUT) else {}
    windows = [] if NIGHT[0] in store else [NIGHT]
    for run_dir in v15_runs():
        name = os.path.basename(run_dir)
        series = os.path.join(run_dir, "series.json")
        if name in store or not os.path.exists(series):
            continue
        stamps = [int(t) for t in json.load(open(series))["throughput"]]
        windows.append((name, min(stamps) - 60, max(stamps) + 60))
    for name, start, end in windows:
        store[name] = fetch(start, end)
        n = len(store[name])
        print(f"{name}: {n} points, {datetime.fromtimestamp(start):%m-%d %H:%M} -> {datetime.fromtimestamp(end):%H:%M}"
              + ("" if n else "  (NOTHING: past Prometheus' retention?)"), flush=True)
    json.dump(store, open(OUT, "w"))
    print(f"{OUT}: {len(store)} windows")

    cpu = json.load(open(CPU_OUT)) if os.path.exists(CPU_OUT) else {}
    for run_dir in v15_runs():
        name = os.path.basename(run_dir)
        series = os.path.join(run_dir, "series.json")
        if name in cpu or not os.path.exists(series):
            continue
        stamps = [int(t) for t in json.load(open(series))["throughput"]]
        r = requests.get(PROM, params={"query": CPU_TOTAL, "start": min(stamps) - 60, "end": max(stamps) + 60,
                                       "step": STEP}, timeout=60)
        r.raise_for_status()
        result = r.json()["data"]["result"]
        cpu[name] = {str(int(t)): round(float(v), 5) for t, v in (result[0]["values"] if result else [])}
        print(f"{name}: total CPU, {len(cpu[name])} points", flush=True)
    json.dump(cpu, open(CPU_OUT, "w"))
    print(f"{CPU_OUT}: {len(cpu)} runs")


if __name__ == "__main__":
    main()
