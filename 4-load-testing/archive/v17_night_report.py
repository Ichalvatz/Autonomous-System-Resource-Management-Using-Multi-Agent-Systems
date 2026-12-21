"""
Report of the mixed night of 2026-12-22 (design_decisions.md A51.6; the normal-load runs of A51.5 included).
  .venv/bin/python3 4-load-testing/archive/v17_night_report.py > 4-load-testing/v17-night-2026-12-22.md
Recorded data only (results_nfr_*.csv, series.json, incident_log.csv, the night's host.log). Per run: the score, the agent's
wake-ups and decisions, and how the Mac did:
  ms per request   CPU of all pods / requests per second, median over the readings of the run; the same runs of the check
                   night (18-19/12) give 8-10 ms, so a run well above it had a slow machine;
  others           CPU of the programs outside the experiment (% of one core, mean; from 01:06 on);
  stall            the machine-stall rule of A40 section 15 (p95 from under 0.25 to over 0.35 s in one 10 s step, load
                   within 5% of 60 s before, the same pods for 60 s and all ready, before any fault).
"""
import csv
import glob
import json
import os
import statistics as st
from datetime import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
LT = os.path.join(ROOT, "4-load-testing")
TAGS = ("v17-night-2026-12-22", "v17-normal10-2026-12-21")
CHECK = "v17-check-2026-12-18"
F = "%Y-%m-%d %H:%M:%S"


def ts(x):
    return datetime.strptime(x, F).timestamp()


def series(run_dir):
    d = json.load(open(os.path.join(ROOT, run_dir, "series.json")))
    return {k: {float(t): float(v) for t, v in s.items()} for k, s in d.items()}


def ms_per_request(s):
    out = [1000 * s["avg_cpu_per_pod"][t] * s["ready_replicas"].get(t, 0) / r for t, r in s["throughput"].items()
           if r > 20 and t in s["avg_cpu_per_pod"] and s["ready_replicas"].get(t) == s["replicas"].get(t)]
    return st.median(out) if out else float("nan")


def stall(s, before):
    times = sorted(s["latency_p95"])
    for a, b in zip(times, times[1:]):
        if b >= before or b - 60 not in s["throughput"] or b not in s["throughput"]:
            continue
        window = [t for t in times if b - 60 <= t <= b]
        pods = {s["replicas"].get(t) for t in window} | {s["ready_replicas"].get(t) for t in window}
        if (s["latency_p95"][a] < 0.25 and s["latency_p95"][b] > 0.35 and len(pods) == 1
                and abs(s["throughput"][b] / s["throughput"][b - 60] - 1) <= 0.05):
            return datetime.fromtimestamp(b).strftime("%H:%M:%S")
    return "-"


rows = []
for path in glob.glob(os.path.join(LT, "results_nfr*.csv")):
    scenario = os.path.basename(path)[len("results_nfr_"):-4] or "baseline"
    rows += [dict(r, scenario=scenario) for r in csv.DictReader(open(path)) if r["notes"].split(" ")[0] in TAGS + (CHECK,)]
rows.sort(key=lambda r: r["start"])
incidents = list(csv.DictReader(open(os.path.join(ROOT, "3-ai-agent", "incident_log.csv"))))
host = []
for line in open(os.path.join(LT, f"{TAGS[0]}.host.log")):
    try:
        host.append((ts(line[:19]), int(line.split("others ")[1].split("%")[0])))
    except (IndexError, ValueError):
        continue

print("# The mixed night of 2026-12-22 (v17 as it is, A51.6; normal load: A51.5)\n")
print("Made by `archive/v17_night_report.py` from recorded data. Rows of 18-19/12 = the check night, for comparison.\n")
print("| Scenario | Method | Start | Violation (s) | After the fault | Recovery (s) | Failed % | Replica-min | Max pods | "
      "Wake-ups | Actions | LLM calls (fallback) | ms per request | Others % | Stall | Battery s |")
print("|" + "---|" * 16)
for r in rows:
    a, b = ts(r["start"]), ts(r["end"])
    s = series(r["run_dir"])
    fault = a + 60 * float(r["fault_at_min"]) if r.get("fault_at_min") else b
    mine = [i for i in incidents if a <= ts(i["woke_at"]) <= b] if r["label"].startswith("llm") else []
    busy = [v for t, v in host if a <= t <= b]
    cells = [r["scenario"], r["label"], r["start"][5:16], r["nfr_violation_s"], r.get("nfr_violation_after_fault_s") or "-",
             r.get("recovery_s") or "-", r["errors_pct"], r["replica_minutes"], f"{max(s['replicas'].values()):.0f}",
             len(mine), "; ".join(i["actions"] or "none" for i in mine) or "-",
             f"{sum(int(i['llm_calls'] or 0) for i in mine)} ({sum(int(i['llm_fallback_calls'] or 0) for i in mine)})",
             f"{ms_per_request(s):.1f}", f"{st.mean(busy):.0f}" if busy else "-", stall(s, fault), r["on_battery_s"]]
    print("| " + " | ".join(str(c) for c in cells) + " |")

print("\n## Every wake-up of the night\n")
for r in rows:
    if not r["label"].startswith("llm") or r["notes"].split(" ")[0] == CHECK:
        continue
    a, b = ts(r["start"]), ts(r["end"])
    print(f"### {r['scenario']}, {r['start']} (`{r['run_dir']}`)\n\nPods: {r['replica_changes']}\n")
    for i in incidents:
        if a <= ts(i["woke_at"]) <= b:
            t = (ts(i["woke_at"]) - a) / 60
            print(f"- **{int(t)}:{round(60 * (t % 1)):02d}**, {float(i['throughput']):.0f} rps on {float(i['replicas']):.0f} pods "
                  f"({float(i['ready_replicas'] or 0):.0f} ready), p95 {float(i['latency_p95']):.2f} s, errors "
                  f"{100 * float(i['error_rate'] or 0):.1f}% → **{i['actions'] or 'no action'}**; {i['verification_detail'] or '-'}\n"
                  f"  - {' '.join(i['final_answer'].split())}")
    print()
