"""
The healthy reference of the Node.js event-loop lag per pod (v14, A33, 2026-11-04), for get_pod_breakdown.

The agent's restart rule names "event-loop lag several times the healthy reference", but until v14 the pod breakdown
gave a healthy reference only for CPU per request, p95 and throttling, so the model compared pods with each other: in
the ingress slowdowns of 1/11 one pod at 0.32 s against 0.08 s read as a bad process state, and the agent restarted.
This measures the lag of healthy traffic: the HPA's normal-load runs still in Prometheus (campaigns of 26/10, 28/10,
1/11), at every 10 s reading where the service was healthy at the ingress (p95 <= the safe level, errors <= the safe
level, every pod ready), one value per pod. Read-only; prints the distribution and writes healthy_lag.json.

Usage (repo root):  .venv/bin/python3 5-ml-training/measure_healthy_lag.py
                    .venv/bin/python3 5-ml-training/measure_healthy_lag.py --window START END   (v15)

v15 (2026-11-23, 750m pods): the source can also be a time window (unix seconds), e.g. the healthy-data collection
(collect_healthy_data.py prints its start and end), and the result also holds the throttling and the CPU per request
of healthy serving pods: with 750m a healthy pod is throttled in ~25-45% of its CFS periods near the top of its band
(pod-size study of 2026-11-22), so v14's fixed "throttling <= 25%" would call every busy healthy pod abnormal.
"""
import csv
import json
import os
import statistics
import sys
from datetime import datetime

import requests

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "3-ai-agent"))
import nfr_metrics  # noqa: E402

LAG = 'max by (pod) (nodejs_eventloop_lag_p99_seconds{namespace="default", pod=~"aiops-backend-deployment-.*"})'
RPS = ('sum by (pod) (rate(http_requests_total{namespace="default", pod=~"aiops-backend-deployment-.*"}[1m]))')
_POD = 'namespace="default", pod=~"aiops-backend-deployment-.*", container!=""'
THROTTLED = (f'sum by (pod) (increase(container_cpu_cfs_throttled_periods_total{{{_POD}}}[1m]))'
             f' / sum by (pod) (increase(container_cpu_cfs_periods_total{{{_POD}}}[1m]))')
CPU = f'sum by (pod) (rate(container_cpu_usage_seconds_total{{{_POD}}}[1m]))'
OUT = os.environ.get("HEALTHY_LAG_OUT", os.path.join(ROOT, "5-ml-training", "healthy_lag.json"))
CAMPAIGNS = ("campaign-2026-10-26", "campaign-2026-10-28", "campaign-2026-11-01")


def by_pod(promql, start, end):
    r = requests.get(f"{nfr_metrics.PROMETHEUS_URL}/api/v1/query_range",
                     params={"query": promql, "start": start, "end": end, "step": 10}, timeout=60).json()
    return {s["metric"].get("pod", "?"): {int(float(t)): float(v) for t, v in s["values"]}
            for s in r["data"]["result"]}


def stats(xs):
    xs = sorted(xs)
    q = lambda p: xs[min(len(xs) - 1, int(p * len(xs)))]
    return {"n": len(xs), "median": round(statistics.median(xs), 4), "p90": round(q(0.90), 4),
            "p99": round(q(0.99), 4), "max": round(xs[-1], 4)}


def main():
    if "--window" in sys.argv:
        i = sys.argv.index("--window")
        start, end = float(sys.argv[i + 1]), float(sys.argv[i + 2])
        windows, source = [(start, end, "window")], (f"window {datetime.fromtimestamp(start):%Y-%m-%d %H:%M} -> "
                                                     f"{datetime.fromtimestamp(end):%H:%M}, readings healthy at the ingress")
    else:
        runs = [r for r in csv.DictReader(open(os.path.join(ROOT, "4-load-testing", "results_nfr.csv")))
                if r["label"] == "hpa" and r["notes"] in CAMPAIGNS]
        windows = [(datetime.strptime(r["start"], "%Y-%m-%d %H:%M:%S").timestamp(),
                    datetime.strptime(r["end"], "%Y-%m-%d %H:%M:%S").timestamp(), r["start"]) for r in runs]
        source = f"HPA normal-load runs of {', '.join(CAMPAIGNS)}, readings healthy at the ingress"
    values, per_run, throttled, cost = [], [], [], []
    for start, end, name in windows:
        ingress = nfr_metrics.fetch_range(start, end)
        lag, rps = by_pod(LAG, start, end), by_pod(RPS, start, end)
        thr, cpu = by_pod(THROTTLED, start, end), by_pod(CPU, start, end)
        n = 0
        for t, p95 in ingress.get("latency_p95", {}).items():
            err = ingress.get("error_rate", {}).get(t, 0.0)
            reps, ready = ingress.get("replicas", {}).get(t), ingress.get("ready_replicas", {}).get(t)
            if p95 > nfr_metrics.SAFE_P95 or err > nfr_metrics.SAFE_ERRORS or not reps or ready != reps:
                continue
            for pod, series in lag.items():
                if t in series and rps.get(pod, {}).get(t, 0) >= 5:   # a serving pod (below ~5 req/s idle CPU dominates)
                    values.append((series[t], rps[pod][t]))
                    n += 1
                    if t in thr.get(pod, {}):
                        throttled.append(thr[pod][t])
                    if t in cpu.get(pod, {}):
                        cost.append(cpu[pod][t] / rps[pod][t])
        per_run.append((name, n))
    lags = sorted(v for v, _ in values)
    q = lambda p: lags[min(len(lags) - 1, int(p * len(lags)))]
    result = {"readings": len(lags), "runs": len(windows), "median_s": round(statistics.median(lags), 3),
              "p90_s": round(q(0.90), 3), "p99_s": round(q(0.99), 3), "max_s": round(lags[-1], 3),
              "throttled_share": stats(throttled) if throttled else None,
              "cpu_per_request_core_s": stats(cost) if cost else None,
              "source": source, "measured": datetime.now().isoformat(timespec="seconds")}
    for lo, hi in ((5, 50), (50, 70), (70, 90), (90, 200)):
        band = sorted(v for v, r in values if lo <= r < hi)
        if band:
            result[f"by_load_{lo}_{hi}_rps"] = {"n": len(band), "median_s": round(statistics.median(band), 3),
                                                "p99_s": round(band[min(len(band) - 1, int(0.99 * len(band)))], 3),
                                                "max_s": round(band[-1], 3)}
    print(json.dumps(result, indent=1))
    print("per run (start, pod readings):", per_run)
    json.dump(result, open(OUT, "w"), indent=1)


if __name__ == "__main__":
    main()
