"""
Offline (no LLM, no cluster): what if an anomalous reading inside the band asked the capacity question for the load that
is coming, load + rising trend x H (design_decisions.md A51.11, the rule written there before this ran)?
  .venv/bin/python3 4-load-testing/ahead_replay.py > 4-load-testing/ahead_replay.md
Recorded series.json (10 s grid) of every normal-load and fault run since 2026-11-23, model p025_8pods. An episode starts at
the first anomalous in-band reading with every pod ready and the count unchanged for 60 s, and ends at a healthy reading,
a pod change, or when the load leaves the band. Limits: the pods follow the recorded run, so what an earlier pod would
have changed afterwards is not simulated; readings use 1 m windows also right after a change.
"""
import csv, glob, json, os, statistics as st, sys
from datetime import datetime
import joblib
LT = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(LT)
sys.path.insert(0, os.path.join(ROOT, "3-ai-agent"))
import health_model as hm  # noqa: E402
B = joblib.load(os.path.join(ROOT, "5-ml-training/data_study/candidates/p025_8pods/health_model.pkl"))
H = (30, 50, 90)
NORMAL, FAULT = ("baseline", "baseline8", "baseline8_var"), ("stuck", "cpuhog")
probe = lambda r, p, e, n: float(hm.decision(B, [dict(throughput=r, latency_p95=p, error_rate=e, replicas=float(n))])[0])


def trend(s, t):
    pts = [((x - t) / 60, s[x]) for x in (t - 10 * k for k in range(6, -1, -1)) if x in s]
    if len(pts) < 4: return None
    mx, my = sum(x for x, _ in pts) / len(pts), sum(y for _, y in pts) / len(pts)
    return sum((x - mx) * (y - my) for x, y in pts) / sum((x - mx) ** 2 for x, _ in pts)


def episodes(s, a, b):
    T = sorted(t for t in s["throughput"] if a <= t <= b); out = []; ep = None
    for t in T:
        r, p, n = s["throughput"][t], s["latency_p95"].get(t), s["replicas"].get(t)
        e = s["error_rate"].get(t, 0); e = 0.0 if e != e else e
        same = n is not None and all(s["replicas"].get(t - 10 * k, n) == n for k in range(7)) and s["ready_replicas"].get(t) == n
        if p is None or p != p or not n or r < 1 or n > 8: ep = None; continue
        inside = probe(r, 0.0, 0.0, n) >= 0
        if ep:
            if not inside:
                ep = None; continue
            if probe(r, p, e, n) >= 0 or s["replicas"][t] != ep["n"]: ep = None; continue
            ep["len"] += 1
        elif same and inside and probe(r, p, e, n) < 0:
            ep = dict(t=t, n=int(n), rps=r, p95=p, len=1, left=None, fire={}); out.append(ep)
        if ep and s["ready_replicas"].get(t) == n:
            g = trend(s["throughput"], t) or 0.0
            for h in H:
                need, _ = hm.min_healthy_pods(B, max(r, r + max(0.0, g) * h / 60))
                if h not in ep["fire"] and need > n: ep["fire"][h] = t - ep["t"]
    # The load left the band = it passed the band top of the episode's pod count within 2 min, as the rule says. (The first
    # version also asked for an unchanged pod count, so a pod the HPA had just added made a needed request "unneeded".)
    for x in out:
        up = [t for t in T if x["t"] < t <= x["t"] + 120 and s["throughput"][t] > B["bands"][x["n"]][1]]
        x["left"] = up[0] - x["t"] if up else None
        x["worst"] = max([s["latency_p95"][t] for t in T if x["t"] <= t <= x["t"] + 60 and s["latency_p95"].get(t, float("nan")) == s["latency_p95"].get(t)] or [0])
    return out


runs, eps = {"normal": 0, "fault": 0}, []
for f in sorted(glob.glob(os.path.join(LT, "results_nfr*.csv"))):
    sc = os.path.basename(f)[len("results_nfr_"):-4] or "baseline"
    kind = "normal" if sc in NORMAL else "fault" if sc in FAULT else None
    if not kind: continue
    for r in csv.DictReader(open(f)):
        path = os.path.join(ROOT, r["run_dir"], "series.json")
        if r["start"] < "2026-11-23" or not os.path.exists(path) or "hog" in r["label"] or "INVALID" in r["label"]: continue
        s = {k: {round(float(t)): float(v) for t, v in x.items()} for k, x in json.load(open(path)).items()}
        ts = lambda x: datetime.strptime(x, "%Y-%m-%d %H:%M:%S").timestamp()
        collapse = float(r["nfr_violation_s"]) > 1500 and kind == "normal"      # only before the collapse is it a normal load
        a, b = ts(r["start"]) + 60, ts(r["end"]); b = a + 20 * 60 if collapse else b
        runs[kind] += 1
        for x in episodes(s, a, b): eps.append(dict(x, kind=kind, run=r["start"][5:16], label=r["label"], at=(x["t"] - a + 60) / 60))
N = [x for x in eps if x["kind"] == "normal"]; F = [x for x in eps if x["kind"] == "fault"]
left = [x for x in N if x["left"]]; stay = [x for x in N if not x["left"]]
print("# The capacity question for the coming load (A51.11)\n\nMade by `ahead_replay.py`. " + f"{runs['normal']} normal-load runs, {runs['fault']} fault runs.\n")
print(f"Normal load: {len(N)} anomalous episodes inside the band; in {len(left)} the load left the band upwards within 2 min "
      f"(median {st.median(x['left'] for x in left):.0f} s later); in {len(stay)} it did not.\n")
print("| H | Faults: requests | Left the band: caught | Seconds gained, median (range) | Unneeded requests | per normal run | Agent wake-ups avoided (3+ readings) | Verdict |\n" + "|---" * 8 + "|")
for h in H:
    ff = [x for x in F if h in x["fire"]]; c = [x for x in left if h in x["fire"] and x["fire"][h] < x["left"]]
    g = [x["left"] - x["fire"][h] for x in c] + [0] * (len(left) - len(c)); ex = [x for x in stay if h in x["fire"]]
    wake = [x for x in N if x["len"] >= 3]; av = [x for x in wake if h in x["fire"] and x["fire"][h] <= 20]
    ok = not ff and st.median(g) >= 10 and len(ex) / runs["normal"] <= .2
    print(f"| {h} s | {len(ff)} of {len(F)} episodes | {len(c)}/{len(left)} | {st.median(g):.0f} ({min(g):.0f}-{max(g):.0f}) | {len(ex)} | {len(ex) / runs['normal']:.2f} | {len(av)}/{len(wake)} | {'pass' if ok else 'fail'} |")
fired = [x for x in stay if 90 in x["fire"]]
print("\nUnneeded requests at H = 90 s by pods: " + ", ".join(f"{n}: {sum(x['n'] == n for x in fired)}" for n in range(1, 9)) +
      f"; p95 above 0.35 s within 1 min of the first reading in {sum(x['worst'] > .35 for x in fired)} of {len(fired)}.")
print("\n| Kind | Run | Label | Minute | Pods | rps | p95 | Anomalous readings | Left the band after | Fires at H=30/50/90 (s) |\n" + "|---" * 10 + "|")
for x in eps:
    print(f"| {x['kind']} | {x['run']} | {x['label']} | {x['at']:.1f} | {x['n']} | {x['rps']:.0f} | {x['p95']:.2f} | {x['len']} | {x['left'] or '-'} | " + " / ".join(str(x['fire'].get(h, '-')) for h in H) + " |")
