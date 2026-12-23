import os,sys,random,statistics as st
os.environ["AIOPS_MAX_PODS"]="6"; os.environ["AIOPS_CAPACITY_TABLE"]="5-ml-training/capacity_table_8pods.json"
sys.path[:0]=["3-ai-agent","4-load-testing","4-load-testing/k6"]
import nfr_metrics, var_sim as vs, joblib, baseline6_var as b6
v=sys.argv[1]; H=float(sys.argv[2])/60; vs.BUNDLE=joblib.load(f"5-ml-training/data_study/margin_or_lag/v_{v}/health_model.pkl"); vs.TABLE={n:x for n,x in vs.TABLE.items() if n<=6}
vs.baseline8_var.base_stages,vs.baseline8_var.CAP=b6.base_stages,b6.CAP
o=vs.variants.capacity_target
def ct(b,x,tr,max_delta=2):
    up=max(0.0,tr or 0.0)*H; n=int(x["replicas"])
    if up and vs.variants.load_in_band(b,x["throughput"],n):
        y=o(b,{**x,"throughput":x["throughput"]+up},tr,max_delta); return y if y is not None and y>n else None
    return o(b,x,tr,max_delta)
vs.variants.capacity_target=ct
R=[vs.simulate(*vs.baseline8_var.profile(s),random.Random(100*s+k)) for s in(1,2,3,4,6) for k in range(8)]
m=lambda k: st.mean(r[k] for r in R)
print(f"{v:5} +{H*60:.0f}s pods-min {m('replica_min'):.1f} | too few ready pods for the real load {m('under_true_s'):.0f} s | correct {m('correct_pct'):.1f}% | requests {m('requests'):.1f} | back-and-forth {m('flaps'):.2f} | max pods seen {max(r['peak'] for r in R)}")
