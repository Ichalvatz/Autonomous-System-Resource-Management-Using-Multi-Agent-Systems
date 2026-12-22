"""Is it the application or the machine that stops the scaling at 5-8 pods? (22/12, A51.16.) Read-only, from Prometheus (kept 10 days).
Every steady minute since 12/12 16:00 with all pods ready, the count unchanged for 3 min and 38-48 rps on EACH pod: the same code doing the
same work per pod, only the number of neighbours differs. The collapsed night of 22/12 (00:00-08:30) is left out. Run from the repo root."""
import statistics as st, time
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
import requests
U = "http://prometheus.aiops/api/v1/query_range"
B = 'pod=~"aiops-backend-deployment.*",container!="",container!="POD"'
CPU = "container_cpu_usage_seconds_total"
Q = {"rps": 'sum(rate(nginx_ingress_controller_requests{host="mwtback.aiops"}[2m]))',
     "n": 'kube_deployment_spec_replicas{deployment="aiops-backend-deployment"}',
     "ready": 'kube_deployment_status_replicas_ready{deployment="aiops-backend-deployment"}',
     "backend": f'sum(rate({CPU}{{{B}}}[2m]))',
     "nginx": f'sum(rate({CPU}{{pod=~"ingress-nginx-controller.*",container!="",container!="POD"}}[2m]))',
     "control": f'sum(rate({CPU}{{pod=~"etcd-.*|kube-scheduler-.*|kube-controller-manager-.*",container!="",container!="POD"}}[2m]))',
     "node": 'sum(rate(node_cpu_seconds_total{mode!~"idle|iowait"}[2m]))',
     "p95": 'histogram_quantile(0.95, sum(rate(nginx_ingress_controller_request_duration_seconds_bucket{host="mwtback.aiops"}[2m])) by (le))',
     "lag": 'avg(nodejs_eventloop_lag_p99_seconds{pod=~"aiops-backend.*"})'}


def series(q):
    out = {}; b = int(time.time()) // 60 * 60; a = int(datetime(2026, 12, 12, 16).timestamp()); s = requests.Session()
    while a < b:
        e = min(b, a + 60 * 5000)
        r = s.get(U, params=dict(query=q, start=a, end=e, step=60), timeout=60).json()["data"]["result"]
        for x in r: out.update({int(t): float(v) for t, v in x["values"] if v != "NaN"})
        a = e + 60
    return out


with ThreadPoolExecutor(5) as ex: D = dict(zip(Q, ex.map(series, Q.values())))
bad = (datetime(2026, 12, 22).timestamp(), datetime(2026, 12, 22, 8, 30).timestamp())
G = defaultdict(list)
for t, n in D["n"].items():
    if bad[0] <= t <= bad[1] or any(t not in D[k] for k in Q): continue
    if n < 1 or any(D["n"].get(t - 60 * k) != n for k in (1, 2, 3)) or D["ready"][t] != n: continue
    if 38 <= D["rps"][t] / n <= 48: G[int(n)].append(t)
med = lambda f, T: st.median(f(t) for t in T)
print(f"{'pods':>4}{'min':>5}{'rps/pod':>9}{'total':>7}{'ms CPU/req':>12}{'p95 s':>8}{'loop lag ms':>13}{'node cores':>12}{'control mc':>12}{'nginx ms/req':>14}")
for n in sorted(G):
    T = G[n]
    print(f"{n:4d}{len(T):5d}{med(lambda t: D['rps'][t]/n, T):9.1f}{med(lambda t: D['rps'][t], T):7.0f}{med(lambda t: 1000*D['backend'][t]/D['rps'][t], T):12.2f}"
          f"{med(lambda t: D['p95'][t], T):8.3f}{med(lambda t: 1000*D['lag'][t], T):13.0f}{med(lambda t: D['node'][t], T):12.2f}{med(lambda t: 1000*D['control'][t], T):12.0f}{med(lambda t: 1000*D['nginx'][t]/D['rps'][t], T):14.3f}")
