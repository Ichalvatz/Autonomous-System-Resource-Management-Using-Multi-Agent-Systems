"""Up-steps of the recorded SVM->HPA normal-load runs (before any collapse): when did the load reading pass the band top at 100 / 95 / 90%, and when did the p95 break the NFR?"""
import csv,json,sys,statistics as st
from datetime import datetime
ts=lambda x: datetime.strptime(x,"%Y-%m-%d %H:%M:%S").timestamp()
S="5-ml-training/data_study/margin_or_lag/"
B={v:{int(n):b[1] for n,b in json.load(open(S+f"v_{v}/r.json"))["passes"][-1]["bands"].items()} for v in("asis","95","90")}
rows=[]
for f in("baseline8","baseline8_var","baseline6_var"):
    for r in csv.DictReader(open(f"4-load-testing/results_nfr_{f}.csv")):
        if "llm" not in r["label"]: continue
        s={k:{round(float(t)):float(v) for t,v in x.items()} for k,x in json.load(open(r["run_dir"]+"/series.json")).items()}
        a=ts(r["start"]); b=a+(19*60 if float(r["nfr_violation_s"])>1500 else 34*60); T=sorted(t for t in s["throughput"] if a<=t<=b and t in s["replicas"]); seen=set()
        for i in range(1,len(T)):
            n0,n1=int(s["replicas"][T[i-1]]),int(s["replicas"][T[i]])
            if n1>n0 and n0<=5 and n0 not in seen:
                seen.add(n0); W=[t for t in T if T[i]-150<=t<=T[i]+90]
                cr={v:next((t for t in W if s["throughput"][t]>B[v][n0] and s["replicas"][t]==n0),None) for v in B}
                def tr(t):
                    P=[(x-t,s["throughput"][x]) for x in T if t-60<=x<=t]
                    if len(P)<4: return 0
                    mx=sum(p for p,_ in P)/len(P); my=sum(q for _,q in P)/len(P); return max(0,sum((p-mx)*(q-my) for p,q in P)/sum((p-mx)**2 for p,_ in P))
                for h in(30,45): cr[f"+{h}s"]=next((t for t in W if s["replicas"][t]==n0 and s["throughput"][t]+tr(t)*h>B["asis"][n0]),None)
                bad=[t for t in W if s["latency_p95"].get(t,0)>.35]
                rows.append((r["start"][5:16],n0,T[i],cr,bad))
for v in("95","90","+30s","+45s"):
    g=[c["asis"]-c[v] for _,_,_,c,_ in rows if c["asis"] and c[v]]; print(v,"asks earlier by, s: median",st.median(g),"range",min(g),max(g),"n",len(g))
print("up-steps",len(rows),"with a violation around them",sum(bool(b) for *_,b in rows))
L=[(n,b[0]-c["asis"] if c["asis"] else None,*[(b[0]-c[v]) if c[v] else None for v in("95","90","+30s","+45s")]) for d,n,t,c,b in rows if b and c["asis"]]
for j,v in enumerate(("asis","95","90","+30s","+45s"),1): print(f"{v:5} violations that start at least 30 s after the request would go: {sum(x[j] is not None and x[j]>=30 for x in L)} of {len(L)}; from 1 pod: {[x[j] for x in L if x[0]==1]}")
for d,n,t,c,b in rows:
    if 0: print(d,f"{n}->",f"violation {10*len(b)} s, starts",{v:(b[0]-c[v] if c[v] else None) for v in c},"s after the band top is passed")
