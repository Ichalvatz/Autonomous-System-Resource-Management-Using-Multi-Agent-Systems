"""A51.12 (22/12): at the three first anomalous readings of the live run (19:41-19:59), would a 30 s window or the question
for the coming load (1 m throughput + rising trend x 1.5 min) have put the load outside the band? Read-only, from Prometheus
(kept 10 days). Run from the repo root."""
import sys, pickle, datetime as dt
sys.path.insert(0,'3-ai-agent')
import nfr_metrics as m, health_model as h, variants as v
try:
    B=h.load("5-ml-training/data_study/candidates/p025_8pods/health_model.pkl")
except Exception:
    import joblib; B=joblib.load("5-ml-training/data_study/candidates/p025_8pods/health_model.pkl")
import numpy as np
top={1:57.0,2:115.7,3:172.7}
real={1:68.5,2:117.3,3:174.5}
for hh,n in (("19:48:17",1),("19:53:28",2),("19:58:59",3)):
    t0=dt.datetime.fromisoformat("2026-12-22T"+hh).timestamp()
    print(f"\n{hh} pods {n} band top {top[n]} real {real[n]}")
    for d in (-30,-20,-10,0,10,20,30):
        t=t0+d; q=m.queries("1m"); q3=m.queries("30s")
        r1=m._query(q["throughput"],at=t); r3=m._query(q3["throughput"],at=t); p1=m._query(q["latency_p95"],at=t); p3=m._query(q3["latency_p95"],at=t)
        xs=[(k*10,m._query(q["throughput"],at=t-60+k*10)) for k in range(7)]
        xs=[(a,b) for a,b in xs if b is not None]
        s=np.polyfit([a/60 for a,_ in xs],[b for _,b in xs],1)[0]
        c=r1+max(0,s)*1.5
        sc=h.score(B,{"throughput":r1,"latency_p95":p1,"error_rate":0.0,"replicas":float(n)})
        print(f"{d:+4d}s 1m {r1:6.1f} in={v.load_in_band(B,r1,n)} | 30s {r3:6.1f} in={v.load_in_band(B,r3,n)} | trend {s:5.1f}/min coming {c:6.1f} in={v.load_in_band(B,c,n)} | p95 1m {p1:.2f} 30s {p3:.2f} score {float(sc):+.2f}")
