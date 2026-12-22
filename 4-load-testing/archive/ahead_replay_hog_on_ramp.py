"""Faults that hit during a ramp (runs the replay left out, label *hog*): would the new question ask for a pod before the agent?"""
import csv,glob,io,json,os,sys,contextlib
sys.path.insert(0,'4-load-testing'); sys.path.insert(0,'3-ai-agent')
with contextlib.redirect_stdout(io.StringIO()): import ahead_replay as ar
from datetime import datetime
ts=lambda x: datetime.strptime(x,"%Y-%m-%d %H:%M:%S").timestamp()
for f in sorted(glob.glob("4-load-testing/results_nfr*.csv")):
    for r in csv.DictReader(open(f)):
        if r["start"]<"2026-11-18" or "INVALID" in r["label"]: continue
        if not ("hog" in r["label"] or "hog" in (r.get("notes") or "") and "baseline" in f or "memtest" in r["label"] and "baseline" in f): continue
        if "cpuhog.csv" in f or "cpuhogone" in f: continue
        p=os.path.join(r["run_dir"],"series.json")
        if not os.path.exists(p): continue
        s={k:{round(float(t)):float(v) for t,v in x.items()} for k,x in json.load(open(p)).items()}
        a=ts(r["start"]); E=[x for x in ar.episodes(s,a+60,a+12*60)]
        print(r["start"],r["label"],[(f"min {(x['t']-a)/60:.1f}",x["n"],round(x["rps"]),round(x["p95"],2),x["len"],"asks at +%s"%x["fire"].get(90)) for x in E])
