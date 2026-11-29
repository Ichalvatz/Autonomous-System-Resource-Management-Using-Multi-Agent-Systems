#!/usr/bin/env python3
"""
The live runs of A37 / A38 (archive/queue_a37_a38.sh, notes = the tag), next to v15's valid runs of the campaigns
(campaign-v15-*, labels llm-v15 and hpa, no INVALID): the same table for every run, then each stage's own question.

Per run: battery seconds, NFR violation and where it falls (violation_split_v15.split_run: over capacity / after a pod
change / capacity enough; model_s = the first two with the backend's own p95 > 0.25 s, A37 rule 5), cost, correct
provisioning, the pod path, the agent's wake-ups, actions and verdicts, re-wakes, LLM calls, memory hits, the actions
taken by code (rule-first) and the anomalies left to the HPA (hybrid).
  - svm (llm-v15-cand-*): cost lower than v15's, no UNSTABLE, no added model_s (A37 rule 5);
  - afterhpa (llm-v15-afterhpa): wake-ups, LLM calls, recovery of the faults, against v15 and the HPA;
  - rule (llm-v15-rulefirst): actions by code / by the LLM, calls;
  - memory (llm-v15-episode) and rulehog (llm-v15-rulefirst-hog): after the cpuhog at 6:00, every wake-up, its
    memory hit, and fault -> STABLE restart;
  - prompt (llm-v15-prompt-*): as svm.
Cost: exact one-sided permutation p of the mean against llm-v15 (all splits of the pooled runs).

  .venv/bin/python3 4-load-testing/archive/a37_a38_report.py [TAG]   -> archive/a37_a38_report.md
"""
import csv
import itertools
import os
import re
import statistics
import sys
from datetime import datetime

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, HERE)
import violation_split_v15 as vs  # noqa: E402

TAG = sys.argv[1] if len(sys.argv) > 1 else "a37-a38-2026-11-27"
FILES = {"baseline": "results_nfr.csv", "stuck": "results_nfr_stuck.csv", "cpuhog": "results_nfr_cpuhog.csv"}
STAMP = "%Y-%m-%d %H:%M:%S"
REF = "llm-v15"


def runs():
    out = []
    for scenario, f in FILES.items():
        path = os.path.join(ROOT, "4-load-testing", f)
        for r in csv.DictReader(open(path, newline="")):
            label, notes = r["label"], r.get("notes") or ""
            if "INVALID" in label:
                continue
            if notes == TAG:
                r["group"] = label
            elif notes.startswith("campaign-v15") and label in (REF, "hpa"):
                r["group"] = f"{label} (v15 campaigns)"
            else:
                continue
            r["scenario"] = scenario
            out.append(r)
    return out


INCIDENTS = list(csv.DictReader(open(os.path.join(ROOT, "3-ai-agent", "incident_log.csv"), newline="")))


def incidents_in(r):
    a, b = datetime.strptime(r["start"], STAMP), datetime.strptime(r["end"], STAMP)
    return [i for i in INCIDENTS if a <= datetime.strptime(i["woke_at"], STAMP) <= b]


def controller(r):
    path = os.path.join(ROOT, r["run_dir"], "controller.log")
    text = open(path, errors="replace").read() if os.path.exists(path) else ""
    return {"wakes": len(re.findall(r"^\[\d\d:\d\d:\d\d\] ANOMALY DETECTED", text, re.M)),
            "left_to_hpa": text.count("explained by capacity: left to the HPA"),
            "by_code": text.count("[A38 rule-first]")}


def fault_at(r):
    p = os.path.join(ROOT, r["run_dir"], "fault_at.txt")
    if os.path.exists(p):
        return datetime.strptime(open(p).read().strip()[:19], STAMP)
    if r.get("fault_at_min"):
        return datetime.fromtimestamp(datetime.strptime(r["start"], STAMP).timestamp() + 60 * float(r["fault_at_min"]))
    return None


def num(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def perm_p(xs, ref):
    """One-sided exact permutation p that mean(xs) < mean(ref) by chance."""
    pooled, k = xs + ref, len(xs)
    d0 = statistics.mean(xs) - statistics.mean(ref)
    count = total = 0
    for idx in itertools.combinations(range(len(pooled)), k):
        a = [pooled[i] for i in idx]
        b = [pooled[i] for i in range(len(pooled)) if i not in idx]
        count += statistics.mean(a) - statistics.mean(b) <= d0 + 1e-9
        total += 1
    return count / total


def main():
    safe = vs.capacity_safe()
    rs = runs()
    for r in rs:
        r["inc"] = incidents_in(r)
        r["log"] = controller(r)
        r["split"] = vs.split_run(r, safe)[0] if r["scenario"] == "baseline" else None
        inc = r["inc"]
        r["actions"] = [f"{i['actions']} ({i['verification'] or '-'})" for i in inc if i["actions"]]
        r["unstable"] = sum(i["verification"].startswith("UNSTABLE") for i in inc)
        r["calls"] = sum(int(i["llm_calls"] or 0) for i in inc)
        r["mem"] = sum(i["memory_hit"] == "True" for i in inc)
    L = [f"# The live runs of A37 / A38 ({TAG})", "",
         f"Generated {datetime.now():%Y-%m-%d %H:%M} by `a37_a38_report.py`. Reference: the valid runs of the v15 "
         "campaigns (campaign-v15-2026-11-23 and -26, labels llm-v15 / hpa). Violation split: over capacity / after a "
         "pod change (60 s) / capacity enough; model = over capacity or after a change with the backend's own p95 > "
         "0.25 s (A37 rule 5). The backend's p95 is the handler's time only and stayed 0.08-0.10 s even with 1 pod above "
         "its break rate (A37, the p03325_d0.5 run), so model = 0 says nothing; over + change is the measure that "
         "attributes.", "",
         "## Normal load (k6/baseline.js, 1→5→1, 48 min)", "",
         "| Group | Run | Start | Battery s | Violation s (over / change / enough; model) | Cost | Correct % | Pod path | "
         "Wake-ups | Actions | UNSTABLE | LLM calls | By code | Left to HPA | Memory hits |",
         "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    groups = {}
    for r in rs:
        if r["scenario"] != "baseline":
            continue
        groups.setdefault(r["group"], []).append(r)
        s = r["split"]
        L.append(f"| {r['group']} | {os.path.basename(r['run_dir'])} | {r['start'][5:16]} | {r['on_battery_s'] or 0} | "
                 f"{r['nfr_violation_s']} ({s['over_capacity']} / {s['after_change']} / {s['capacity_enough']}; "
                 f"{s['model_s']}) | {r['replica_minutes']} | {r['correct_prov_pct']} | {r['replica_changes']} | "
                 f"{len(r['inc'])} | {'; '.join(r['actions']) or '-'} | {r['unstable']} | {r['calls']} | "
                 f"{r['log']['by_code']} | {r['log']['left_to_hpa']} | {r['mem']} |")
    ref_cost = [num(r["replica_minutes"]) for r in groups.get(f"{REF} (v15 campaigns)", [])]
    L += ["", "| Group | Runs | Cost (mean ± sd) | p (cost < v15) | Violation s (mean) | Over + change s (mean) | "
          "Model violation s (sum) | UNSTABLE | LLM calls per run | Wake-ups per run |",
          "|---|---|---|---|---|---|---|---|---|---|"]
    for g, xs in groups.items():
        cost = [num(r["replica_minutes"]) for r in xs]
        sd = f" ± {statistics.stdev(cost):.1f}" if len(cost) > 1 else ""
        p = f"{perm_p(cost, ref_cost):.3f}" if ref_cost and not g.startswith(REF + " ") and not g.startswith("hpa") \
            else "–"
        L.append(f"| {g} | {len(xs)} | {statistics.mean(cost):.1f}{sd} | {p} | "
                 f"{statistics.mean(num(r['nfr_violation_s']) for r in xs):.0f} | "
                 f"{statistics.mean(r['split']['over_capacity'] + r['split']['after_change'] for r in xs):.0f} | "
                 f"{sum(r['split']['model_s'] for r in xs)} | "
                 f"{sum(r['unstable'] for r in xs)} | {statistics.mean(r['calls'] for r in xs):.1f} | "
                 f"{statistics.mean(len(r['inc']) for r in xs):.1f} |")
    L += ["", "## Faults (stuck, cpuhog at t = 4 min)", "",
          "| Group | Scenario | Run | Battery s | Recovery s | Errors % | Cost | Pod path | Wake-ups (first after the fault) | "
          "Actions | LLM calls | Left to HPA |", "|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for r in rs:
        if r["scenario"] == "baseline":
            continue
        f = fault_at(r)
        first = next((i for i in r["inc"] if f and datetime.strptime(i["woke_at"], STAMP) >= f), None)
        when = f"+{(datetime.strptime(first['woke_at'], STAMP) - f).total_seconds():.0f} s" if first else "-"
        L.append(f"| {r['group']} | {r['scenario']} | {os.path.basename(r['run_dir'])} | {r['on_battery_s'] or 0} | "
                 f"{r['recovery_s'] or 'never'} | {r['errors_pct']} | {r['replica_minutes']} | {r['replica_changes']} | "
                 f"{len(r['inc'])} ({when}) | {'; '.join(r['actions']) or '-'} | {r['calls']} | "
                 f"{r['log']['left_to_hpa']} |")
    ep = [r for r in rs if r["group"] in ("llm-v15-episode", "llm-v15-rulefirst-hog")]
    if ep:
        L += ["", "## Normal load + cpuhog at 6:00 of k6 (memory as an episode; rule-first, A38 4.3)", "",
              "| Group | Run | Fault at | After the fault: each wake-up (+s, memory hit, actions, verdict) | "
              "Fault → STABLE restart |", "|---|---|---|---|---|"]
        for r in ep:
            f = fault_at(r)
            after = [i for i in r["inc"] if f and datetime.strptime(i["woke_at"], STAMP) >= f]
            cells = [f"+{(datetime.strptime(i['woke_at'], STAMP) - f).total_seconds():.0f} s mem {i['memory_hit']} "
                     f"{i['actions'] or 'no action'} ({i['verification'] or '-'})" for i in after]
            done = next((i for i in after if "restart" in i["actions"] and i["verification"] == "STABLE"), None)
            fix = (f"{(datetime.strptime(done['woke_at'], STAMP) - f).total_seconds() + float(done['total_seconds']):.0f} s"
                   if done else "never")
            L.append(f"| {r['group']} | {os.path.basename(r['run_dir'])} | {f:%H:%M:%S} | {'; '.join(cells) or '-'} | {fix} |")
        L += ["", "Reference (v14, 18/11, memory on as usual): run 1 scale 1→2 → UNSTABLE → restart, 2:15; run 2 "
              "restart at once, 1:23."]
    out = os.path.join(HERE, "a37_a38_report.md")
    open(out, "w").write("\n".join(L) + "\n")
    print("\n".join(L))


if __name__ == "__main__":
    main()
