"""
A44, after the hold of 12/12 (written after the data, not a declared rule): what the machine did in each held step at
56.8 rps on 1 pod. Per step, the means over its last 30 s (15 s resolution, Prometheus): the pod's CPU (cores) and CPU
per request (ms), throttling (share of CFS periods), the backend's handler p95, the event-loop lag p99, the CPU busy in
the whole Docker VM (every container, not idle / iowait / steal), steal, and the login share of the requests.
Prometheus keeps 10 days: the output is saved in latency_curve/hold1_machine.txt.
Usage (repo root): .venv/bin/python3 5-ml-training/data_study/latency_curve_hold_machine.py > 5-ml-training/data_study/latency_curve/hold1_machine.txt
"""
import csv, sys, statistics as st, requests
from datetime import datetime
sys.path.insert(0, '3-ai-agent')
P = "http://prometheus.aiops/api/v1/query_range"
POD = 'pod=~"aiops-backend-deployment.*"'
Q = {
 "cpu": f'sum(rate(container_cpu_usage_seconds_total{{{POD},container!=""}}[1m]))',
 "thr": f'sum(increase(container_cpu_cfs_throttled_periods_total{{{POD},container!=""}}[1m]))/sum(increase(container_cpu_cfs_periods_total{{{POD},container!=""}}[1m]))',
 "rps": 'sum(rate(http_request_duration_seconds_count{app="aiops-backend"}[1m]))',
 "handler": 'histogram_quantile(0.95, sum by (le) (rate(http_request_duration_seconds_bucket{app="aiops-backend"}[1m])))',
 "lag": f'max(nodejs_eventloop_lag_p99_seconds{{{POD}}})',
 "vm_busy": 'sum(rate(node_cpu_seconds_total{mode!~"idle|iowait|steal"}[1m]))',
 "steal": 'sum(rate(node_cpu_seconds_total{mode="steal"}[1m]))',
 "login_share": 'sum(rate(http_request_duration_seconds_count{app="aiops-backend",route="/login"}[1m]))/sum(rate(http_request_duration_seconds_count{app="aiops-backend"}[1m]))',
}
day = "2026-12-12"
start = datetime.fromisoformat(f"{day} 16:12:00").timestamp(); end = datetime.fromisoformat(f"{day} 16:59:00").timestamp()
data = {}
for k, q in Q.items():
    r = requests.get(P, params={"query": q, "start": start, "end": end, "step": 15}, timeout=30).json()
    res = r["data"]["result"]
    data[k] = {int(float(t)): float(v) for t, v in res[0]["values"]} if res else {}
rows = [r for r in csv.DictReader(open('5-ml-training/data_study/latency_curve/hold1.csv')) if r["share"] == "hold"]
print("step time  p95max broke | cpu  cpu/req(ms) thr  handler lag  vm_busy steal login%")
for n, r in enumerate(rows, 1):
    t = datetime.fromisoformat(f"{day} {r['time']}").timestamp()     # the +89 reading's time? use as the step's end
    pick = lambda k: [v for ts, v in data[k].items() if t - 30 <= ts <= t]
    m = lambda k: st.mean(pick(k)) if pick(k) else float('nan')
    p95 = max(float(r[f"p95_{x}"]) for x in (60, 75, 89))
    print(f"{n:2d} {r['time']} {p95:.3f} {'B' if r['broke']=='True' else ' '} | {m('cpu'):.3f} {1000*m('cpu')/m('rps'):.2f} {m('thr'):.2f} {m('handler'):.3f} {m('lag'):.3f} {m('vm_busy'):.2f} {m('steal'):.3f} {100*m('login_share'):.1f}")
