"""Machine-speed gauge: CPU of the control plane (etcd + scheduler + controller-manager), constant work, by day and load."""
import requests, time, statistics as st
from datetime import datetime
from collections import defaultdict
U="http://prometheus.aiops/api/v1/query_range"
def rng(q,a,b,step=60):
    out={}
    while a<b:
        e=min(b,a+step*5000); r=requests.get(U,params=dict(query=q,start=a,end=e,step=step),timeout=60).json()["data"]["result"]
        if r: out.update({int(t):float(v) for t,v in r[0]["values"]})
        a=e+step
    return out
b=int(time.time())//60*60; a=b-10*86400
c=rng('1000*sum(rate(container_cpu_usage_seconds_total{pod=~"etcd-.*|kube-scheduler-.*|kube-controller-manager-.*",container!="",container!="POD"}[2m]))',a,b)
r=rng('sum(rate(nginx_ingress_controller_requests{host="mwtback.aiops"}[2m]))',a,b)
k=rng('1000*sum(rate(container_cpu_usage_seconds_total{pod=~"aiops-backend-deployment.*",container!="",container!="POD"}[2m]))',a,b)
bins=((40,70),(90,120),(150,180),(200,240),(280,340))
g=defaultdict(lambda: defaultdict(list)); gk=defaultdict(lambda: defaultdict(list))
for t,x in r.items():
    if t not in c: continue
    d=datetime.fromtimestamp(t); key=d.strftime("%d/%m ")+("00-08" if d.hour<8 else "08-16" if d.hour<16 else "16-24")
    for lo,hi in bins:
        if lo<=x<hi: g[key][(lo,hi)].append(c[t]); gk[key][(lo,hi)].append(k.get(t,0)/x)
print("control plane millicores (backend ms/request), median, by rps\n"+f"{'':13}"+"".join(f"{f'{lo}-{hi}':>16}" for lo,hi in bins))
for key in sorted(g,key=lambda s:(s[3:5],s[:2],s[6:])): print(f"{key:13}"+"".join(f"{st.median(g[key][z]):7.0f} ({st.median(gk[key][z]):4.1f}) " if len(g[key][z])>=2 else f"{'-':>16}" for z in bins))
