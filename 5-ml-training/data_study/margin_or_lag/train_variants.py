"""Trial models from the same 1-6 pod readings: as is / readings jittered +-5% in load (simulated) / band tops at 95% and 90% of the measured capacity."""
import sys, pathlib, contextlib, io, json
import numpy as np
R=pathlib.Path("/Users/ioannischalvatzis/Documents/LLM_AGENT/5-ml-training/data_study"); sys.path.insert(0,str(R)); sys.argv=["train8.py"]
import train8 as t, train_health_baseline as tb, joblib
which=sys.argv0 if hasattr(sys,'argv0') else None
import os; which=os.environ["VARIANT"]
S=pathlib.Path(__file__).parent; t.PODS=list(range(1,7)); D=S/f"v_{which}"; t.OUT_DIR=D; D.mkdir(exist_ok=True); t.REPORT=D/"r.md"; t.JSON=D/"r.json"
if which in("95","90"):
    f=int(which)/100; o=t.table; t.table=lambda: {n:round(v*f,1) for n,v in o().items()}
if which=="jitter":
    o=t.cut; rng=np.random.default_rng(1)
    def cut(data,safe,override=None):
        h,lo=o(data,safe,override); h=h.copy(); h["throughput"]*=rng.uniform(.95,1.05,len(h)); h["throughput"]=h["throughput"].clip(lower=1.0); return h,lo
    t.cut=cut
with contextlib.redirect_stdout(io.StringIO()): t.main()
r=json.load(open(t.JSON)); p=r["passes"][-1]
print(f"{which:7} gamma {p['gamma']} probe failures {p['probe_failures']} monotone {p['monotone']} margin/noise {p['margin_over_noise']} bands",{n:tuple(round(x,1) for x in b) for n,b in p["bands"].items()}, p["failed"][:2])
