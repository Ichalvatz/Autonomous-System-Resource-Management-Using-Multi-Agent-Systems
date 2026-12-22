"""Same ramps (2 pods 95-116 rps, 3 pods 145-172 rps), 13/12 -> today: what the pods and the machine did, from Prometheus."""
import sys, json, os
from datetime import datetime
from concurrent.futures import ThreadPoolExecutor
sys.path.insert(0,'3-ai-agent')
import nfr_metrics as m
ts=lambda x: datetime.strptime(x,"%Y-%m-%d %H:%M:%S").timestamp()
P='namespace="default",pod=~"aiops-backend-deployment.*"'
# end of the ramp = the capacity request (2->3, 3->4)
R={"13/12a":("2026-12-13 14:12:39","2026-12-13 14:18:41"),"13/12b":("2026-12-13 16:05:27","2026-12-13 16:11:29"),
   "19/12":("2026-12-19 03:08:50","2026-12-19 03:14:31"),"22/12 00h":("2026-12-22 00:05:38",None),"22/12 04h":("2026-12-22 04:13:46","2026-12-22 04:19:17"),
   "22/12 06h":("2026-12-22 06:39:07","2026-12-22 06:44:29"),"live":("2026-12-22 19:54:05","2026-12-22 19:59:19")}
Q={"p95":m.queries("1m")["latency_p95"],"rps":m.queries("1m")["throughput"],
 "backend cores":'sum(rate(container_cpu_usage_seconds_total{pod=~"aiops-backend-deployment.*",container!="",container!="POD"}[1m]))',
 "throttled":'sum(rate(container_cpu_cfs_throttled_periods_total{pod=~"aiops-backend-deployment.*",container!=""}[1m]))/sum(rate(container_cpu_cfs_periods_total{pod=~"aiops-backend-deployment.*",container!=""}[1m]))',
 "node busy":'sum(rate(node_cpu_seconds_total{mode!~"idle|iowait"}[1m]))',
 "node steal":'sum(rate(node_cpu_seconds_total{mode="steal"}[1m]))',
 "other pods":'sum(rate(container_cpu_usage_seconds_total{pod!="",pod!~"aiops-backend-deployment.*",container!="",container!="POD"}[1m]))',
 "mem avail GB":'node_memory_MemAvailable_bytes/1e9',"load1":'node_load1',
 "psi cpu":'rate(node_pressure_cpu_waiting_seconds_total[1m])'}
def q(a):
    try: return m._query(*a[:1],at=a[1])
    except Exception as e: return None
for i,name in ((0,"2 pods, 20 s before the request"),(1,"3 pods, 20 s before the request")):
    print("\n"+name+"\n"+"".join(f"{k:>14}" for k in ["run"]+list(Q)+["ms/req"]))
    for run,t in R.items():
        if not t[i]: continue
        with ThreadPoolExecutor(8) as ex: v=dict(zip(Q,ex.map(q,[(x,ts(t[i])-20) for x in Q.values()])))
        v["ms"]=1000*v["backend cores"]/v["rps"] if v["backend cores"] and v["rps"] else None
        print(f"{run:>14}"+"".join(f"{x:14.3f}" if x is not None else f"{'-':>14}" for x in v.values()))
