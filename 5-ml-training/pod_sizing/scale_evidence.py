#!/usr/bin/env python3
"""For every step of the 750m scale study (22/11), the resources of the whole machine from Prometheus:
where the ingress latency comes from (nginx's own time vs the upstream = the pods), the VM's CPU, CPU pressure,
CPU per namespace, the spread of requests over pods, throttling per pod.

Run 2026-11-28 (Prometheus keeps 10 days), kept here 2026-11-29:
  python3 scale_evidence.py scale_750m_20261122_2131_steps.csv 2026-11-22 scale_750m_20261122_2131_machine.json
Findings: worklog 22/11 "Διόρθωση 29/11"."""
import json
import sys
from datetime import datetime
from zoneinfo import ZoneInfo

import pandas as pd
import requests

PROM = "http://prometheus.aiops/api/v1/query"
TZ = ZoneInfo("Europe/Athens")
H = 'host="mwtback.aiops"'
POD = 'namespace="default", pod=~"aiops-backend-deployment-.*"'

Q = {
    "ingress_p95": f'histogram_quantile(0.95, sum by (le)(rate(nginx_ingress_controller_request_duration_seconds_bucket{{{H}}}[1m])))',
    "upstream_p95": f'histogram_quantile(0.95, sum by (le)(rate(nginx_ingress_controller_response_duration_seconds_bucket{{{H}}}[1m])))',
    "ingress_mean": f'sum(rate(nginx_ingress_controller_request_duration_seconds_sum{{{H}}}[1m])) / sum(rate(nginx_ingress_controller_request_duration_seconds_count{{{H}}}[1m]))',
    "upstream_mean": f'sum(rate(nginx_ingress_controller_response_duration_seconds_sum{{{H}}}[1m])) / sum(rate(nginx_ingress_controller_response_duration_seconds_count{{{H}}}[1m]))',
    "connect_mean": f'sum(rate(nginx_ingress_controller_connect_duration_seconds_sum{{{H}}}[1m])) / sum(rate(nginx_ingress_controller_connect_duration_seconds_count{{{H}}}[1m]))',
    "handler_mean": 'sum(rate(http_request_duration_seconds_sum{app="aiops-backend"}[1m])) / sum(rate(http_request_duration_seconds_count{app="aiops-backend"}[1m]))',
    "vm_busy": 'sum(rate(node_cpu_seconds_total{mode!="idle"}[1m]))',
    "vm_steal": 'sum(rate(node_cpu_seconds_total{mode="steal"}[1m]))',
    "psi_cpu_wait": 'sum(rate(node_pressure_cpu_waiting_seconds_total[1m]))',
    "cpu_backend": f'sum(rate(container_cpu_usage_seconds_total{{{POD}, container="aiops-backend-container"}}[1m]))',
    "cpu_ingress": 'sum(rate(container_cpu_usage_seconds_total{namespace="ingress-nginx", container!="", container!="POD"}[1m]))',
    "cpu_monitoring": 'sum(rate(container_cpu_usage_seconds_total{namespace="monitoring", container!="", container!="POD"}[1m]))',
    "cpu_kube": 'sum(rate(container_cpu_usage_seconds_total{namespace="kube-system", container!="", container!="POD"}[1m]))',
    "rps_pod_max": 'max(sum by (pod)(rate(http_request_duration_seconds_count{app="aiops-backend"}[1m])))',
    "rps_pod_min": 'min(sum by (pod)(rate(http_request_duration_seconds_count{app="aiops-backend"}[1m])))',
    "cpu_pod_max": f'max(sum by (pod)(rate(container_cpu_usage_seconds_total{{{POD}, container="aiops-backend-container"}}[1m])))',
    "thr_pod_max": f'max(sum by (pod)(increase(container_cpu_cfs_throttled_periods_total{{{POD}, container!=""}}[1m])) / sum by (pod)(increase(container_cpu_cfs_periods_total{{{POD}, container!=""}}[1m])))',
    "lag_p99_max": f'max(nodejs_eventloop_lag_p99_seconds{{{POD}}})',
    "lag_mean_max": f'max(nodejs_eventloop_lag_mean_seconds{{{POD}}})',
    "restarts": f'sum(kube_pod_container_status_restarts_total{{{POD}}})',
}


def q(expr, t):
    r = requests.get(PROM, params={"query": expr, "time": t}, timeout=30).json()["data"]["result"]
    return float(r[0]["value"][1]) if r else None


def main(steps_csv, day, out_json):
    d = pd.read_csv(steps_csv)
    rows = []
    for _, s in d.iterrows():
        hh, mm, ss = map(int, s["timestamp"].split(":"))
        t = datetime(*day, hh, mm, ss, tzinfo=TZ).timestamp()
        row = {"timestamp": s["timestamp"], "replicas": int(s["replicas"]), "rate": s["rate"],
               "throughput": round(s["throughput"], 1), "k6_dropped": s["k6_dropped"]}
        for k, e in Q.items():
            v = q(e, t)
            row[k] = None if v is None else round(v, 4)
        rows.append(row)
        print(row, flush=True)
    json.dump(rows, open(out_json, "w"), indent=1)


if __name__ == "__main__":
    main(sys.argv[1], tuple(map(int, sys.argv[2].split("-"))), sys.argv[3])
