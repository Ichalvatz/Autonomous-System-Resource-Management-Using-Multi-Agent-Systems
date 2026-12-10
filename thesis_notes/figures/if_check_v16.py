"""
The Isolation Forest against the v16 model on the v16 model's own training data (design_decisions.md A43; the
supervisors' meeting of 7/12, topic 2: the IF goes in the paper, not in the presentation). A quick check made for the
analysis on 10/12, kept so its numbers can be reproduced when the paper is written. No LLM, no cluster, seconds.

The data: the 916 healthy readings of p025_d0.5 (data_study/healthy_run*.csv cut as study.py cuts them). IF: 200 trees,
contamination 0.02 (= the SVM's nu), 20 seeds, on the raw features (throughput, p95, errors, pods) and on the SVM's own
inputs (health_model.transform). Run from the repo root:  .venv/bin/python3 thesis_notes/figures/if_check_v16.py
"""
import os, sys
import numpy as np, pandas as pd
ROOT = os.getcwd()
for p in ["3-ai-agent", "5-ml-training", "5-ml-training/data_study"]:
    sys.path.insert(0, os.path.join(ROOT, p))
import health_model as hm, nfr_metrics as nfr
import study
import train_health_baseline as tb
from sklearn.ensemble import IsolationForest

health, safe, lo = study.cut(study.collections(), 0.25, "d0.5")
bundle = hm.load(os.path.join(ROOT, "5-ml-training/data_study/candidates/p025_d0.5/health_model.pkl"))
raw = ["throughput", "latency_p95", "error_rate", "replicas"]
print("training readings:", len(health), "| bands:", bundle["bands"])
x = hm.transform(bundle["params"], health[raw])
print("transformed latency / errors in training: min-max", x[:, 1].min(), x[:, 1].max(), "/", x[:, 2].min(), x[:, 2].max())
print("raw p95 in training: %.3f-%.3f s; raw errors max %.4f" % (health.latency_p95.min(), health.latency_p95.max(), health.error_rate.max()))

b = {int(k): v for k, v in bundle["bands"].items()}
one = health[health.replicas == 1]
p95m = float(one.latency_p95.median())
mid1 = (b[1][0] + b[1][1]) / 2
pts = [
 ("1 pod, mid-band, healthy", mid1, p95m, 0, 1),
 ("1 pod, mid-band, p95 0.35 s (NFR)", mid1, 0.35, 0, 1),
 ("1 pod, mid-band, p95 0.5 s", mid1, 0.5, 0, 1),
 ("1 pod, mid-band, p95 1.4 s (cpuhog-like)", mid1, 1.4, 0, 1),
 ("1 pod, mid-band, p95 5 s", mid1, 5.0, 0, 1),
 ("1 pod, mid-band, errors 1% (NFR)", mid1, p95m, 0.01, 1),
 ("1 pod, stuck-like: p95 4.6 s, errors 50%", 35.2, 4.6, 0.50, 1),
 ("1 pod, load 1.2x band top, p95 healthy", 1.2 * b[1][1], p95m, 0, 1),
 ("1 pod, 200 rps, p95 healthy", 200, p95m, 0, 1),
 ("2 pods, 0.5x band bottom (waste)", 0.5 * b[2][0], float(health[health.replicas == 2].latency_p95.median()), 0, 2),
 ("5 pods, 0.3x band bottom (waste)", 0.3 * b[5][0], float(health[health.replicas == 5].latency_p95.median()), 0, 5),
]
df = pd.DataFrame([dict(zip(["name"] + raw, (n, t, l, e, r))) for n, t, l, e, r in pts])
svm = hm.scores(bundle, df[raw])
seeds = range(20)
flags_raw, sc_raw, flags_tr = np.zeros(len(df)), [], np.zeros(len(df))
xt = hm.transform(bundle["params"], df[raw])
for s in seeds:
    f = IsolationForest(n_estimators=200, contamination=tb.NU, random_state=s).fit(health[raw])
    d = f.decision_function(df[raw]); sc_raw.append(d); flags_raw += d < 0
    g = IsolationForest(n_estimators=200, contamination=tb.NU, random_state=s).fit(x)
    flags_tr += g.decision_function(xt) < 0
sc_raw = np.array(sc_raw)
print(f"\n{'state':45s} {'SVM score':>10s} {'IF raw: flagged /20':>20s} {'IF raw score (seed 0)':>22s} {'IF on SVM inputs: /20':>22s}")
for i, (n, *_ ) in enumerate(pts):
    print(f"{n:45s} {svm[i]:10.2f} {int(flags_raw[i]):>20d} {sc_raw[0][i]:22.4f} {int(flags_tr[i]):>22d}")

# the trajectory a verification would see while a restart recovers: p95 5 -> 2 -> 1 -> 0.5 -> 0.3 s at 1 pod mid-band
rec = pd.DataFrame({"throughput": mid1, "latency_p95": [5.0, 2.0, 1.0, 0.5, 0.3], "error_rate": 0.0, "replicas": 1.0})
f0 = IsolationForest(n_estimators=200, contamination=tb.NU, random_state=0).fit(health[raw])
print("\nrecovery p95 5 -> 2 -> 1 -> 0.5 -> 0.3 s:  SVM", np.round(hm.scores(bundle, rec[raw]), 2),
      " IF", np.round(f0.decision_function(rec[raw]), 4))
