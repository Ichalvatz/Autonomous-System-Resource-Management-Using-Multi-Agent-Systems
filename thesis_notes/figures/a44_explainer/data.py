"""A44 explainer: the data behind the figures, from recorded files only (no measurement).
Writes data.json next to this file. Run: .venv/bin/python3 thesis_notes/figures/a44_explainer/data.py"""
import csv, glob, json, datetime as dt
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
LC = ROOT / "5-ml-training/data_study/latency_curve"
NFR = 0.35

def broke(r):
    return (max(float(r[k]) for k in ("p95_60", "p95_75", "p95_89")) > NFR
            or max(float(r[k]) for k in ("err_60", "err_75", "err_89")) > 0.01)

ladders = {}
for f in sorted(glob.glob(str(LC / "run[0-9].csv"))):
    for r in csv.DictReader(open(f)):
        if r["pods"] != "1" or r["power"] != "AC":
            continue
        ladders.setdefault(int(r["rep"]), []).append({
            "rate": round(float(r["rate"]), 1), "share": float(r["share"]), "time": r["time"],
            "p95": [round(float(r[k]), 3) for k in ("p95_60", "p95_75", "p95_89")],
            "broke": broke(r)})

# v16.1 campaign, normal load: the 1->2 request (controller.log) and the series around it
runs = []
for run, req in (("eval_svmhpa_20261206_1808", "18:18:16"), ("eval_svmhpa_20261206_2239", "22:49:15"),
                 ("eval_svmhpa_20261207_0310", "03:20:13")):
    d = json.load(open(ROOT / "4-load-testing" / run / "series.json"))
    ts = sorted(int(t) for t in d["throughput"])
    day = dt.datetime.fromtimestamp(ts[0]).date()
    r = dt.datetime.combine(day, dt.time.fromisoformat(req))
    if r.timestamp() < ts[0]:
        r += dt.timedelta(days=1)
    r = r.timestamp()
    pts = [{"t": int(t - r), "rps": round(float(d["throughput"][str(t)]), 1),
            "p95": round(float(d["latency_p95"].get(str(t)) or 0), 3),
            "ready": int(float(d["ready_replicas"].get(str(t)) or 0))}
           for t in ts if -60 <= t - r <= 120]
    runs.append({"run": run, "request": req, "points": pts})

out = {
    "ladders": ladders,
    "curve": {"C": 67.6, "S": 56.8},  # latency_curve_p_rule.md, 1 pod, 7 ladders
    "perN": [  # latency_curve_p_rule.md section 1; v16 tops from data_study/study.md
        {"n": 1, "C": 67.6, "S": 56.8, "lo": 52.0, "hi": 61.2, "v16": 56.9},
        {"n": 2, "C": 133.2, "S": 118.9, "lo": 115.0, "hi": 123.3, "v16": 115.7},
        {"n": 3, "C": 200.6, "S": 185.9, "lo": 181.1, "hi": 194.1, "v16": 173.1},
        {"n": 4, "C": 258.3, "S": 239.3, "lo": 233.2, "hi": 250.0, "v16": 228.2},
        {"n": 5, "C": 297.6, "S": 271.4, "lo": 257.9, "hi": 299.7, "v16": 269.7}],
    "pMin": 0.841,
    "v161": runs,
}
(Path(__file__).parent / "data.json").write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")))
print({k: len(v) for k, v in ladders.items()}, [len(r["points"]) for r in runs])
