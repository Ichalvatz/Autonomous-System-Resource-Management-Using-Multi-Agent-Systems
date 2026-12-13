#!/usr/bin/env python3
"""
A47 (2026-12-13): the report of the 1-8 pod live check (archive/queue_8pods_check.sh, queue_8pods_agent.sh), one run per
method on k6/baseline8.js. From recorded files only (results_nfr_baseline8.csv, each run's series.json and controller.log).

  1. Per method: NFR violation, errors, cost (replica-minutes), correct provisioning (against capacity_table_8pods.json),
     scale actions, battery; for the agent, the capacity requests, the HPA's applications, the follow verdicts, the
     agent's wakes and LLM calls.
  2. Per phase of the scenario (each 3-min ramp and plateau, from baseline8.js): the count the load needs and the share of
     the phase each method spent at each pod count, i.e. how it handled the small margins at 6-8 pods.
  3. The pod-count path and its direction reversals (the scenario turns once, at the top: any other turn is the count
     going back and forth).

  4. p95 on each plateau (median of its last 2 min, every pod ready) for these runs, the first pair (13/12 12:44 / 13:59)
     and the night's healthy ramps at the same pod count within ±8 rps (data_study/healthy_p678_run*.csv, 13/12 night).
  5. With --suffix r2: the host's CPU outside Docker's VM during each run (archive/queue_8pods_rerun_host.log).

  .venv/bin/python3 4-load-testing/pods8_check_report.py              -> 4-load-testing/archive/pods8_check.md
  .venv/bin/python3 4-load-testing/pods8_check_report.py --suffix r2  -> archive/pods8_check_r2.md (labels *-r2, rerun)
"""
import csv
import json
import os
import re
import statistics
import sys
from datetime import datetime

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import svm_hpa_log  # noqa: E402

RESULTS = os.path.join(HERE, "results_nfr_baseline8.csv")
SCRIPT = os.path.join(HERE, "k6", "baseline8.js")
REPORT = os.path.join(HERE, "archive", "pods8_check.md")
BASE = ("llm-v16.1-8pods", "hpa-8pods")
LABELS = BASE
HOST_LOGS = {"r2": os.path.join(HERE, "archive", "queue_8pods_rerun_host.log")}
NIGHT = [os.path.join(ROOT, "5-ml-training", "data_study", f"healthy_p678_run{i}.csv") for i in (1, 2, 3)]


def phases():
    """[(start_s, end_s, rps, needed, kind)] from the stages of baseline8.js."""
    out, t, need = [], 0, 1
    for d, target, comment in re.findall(r"duration: '(\d+)m', target: (\d+) },[ \t]*// [\d.]+ rps[ \t]*(.*)$", open(SCRIPT).read(), re.M):
        m = re.search(r"(UP|DOWN) to (\d+)", comment)
        kind = "plateau"
        if m:
            need, kind = int(m.group(2)), f"ramp {m.group(1).lower()}"
        elif "warm-up" in comment:
            kind = "warm-up"
        out.append((t, t + 60 * int(d), int(target) / 10, need, kind))
        t += 60 * int(d)
    return out


def latest(label):
    rows = [r for r in csv.DictReader(open(RESULTS))] if os.path.exists(RESULTS) else []
    rows = [r for r in rows if r["label"] == label]
    return rows[-1] if rows else None


def series(run_dir):
    s = json.load(open(os.path.join(ROOT, run_dir, "series.json")))
    return {name: {int(t): v for t, v in vals.items()} for name, vals in s.items()}


def path_of(reps, t0):
    changes, prev = [], None
    for t in sorted(reps):
        n = int(round(reps[t]))
        if prev is not None and n != prev:
            changes.append((t - t0, prev, n))
        prev = n
    turns = sum(1 for a, b in zip(changes, changes[1:]) if (a[2] - a[1]) * (b[2] - b[1]) < 0)
    return changes, turns


def plateau_p95(label, ph):
    """{plateau start: {pods: (median throughput, median p95, readings)}} over the last 2 min of each plateau."""
    r = latest(label)
    if not r:
        return {}
    t0 = datetime.strptime(r["start"], "%Y-%m-%d %H:%M:%S").timestamp()
    s = series(r["run_dir"])
    out = {}
    for a, b, rps, need, kind in ph:
        if kind != "plateau":
            continue
        by = {}
        for t, p in s["latency_p95"].items():
            n = int(round(s["replicas"].get(t, 0)))
            if b - 120 <= t - t0 < b and p is not None and int(round(s["ready_replicas"].get(t, -1))) == n:
                by.setdefault(n, []).append((s["throughput"][t], p))
        out[a] = {n: (statistics.median(x for x, _ in v), statistics.median(y for _, y in v), len(v)) for n, v in by.items()}
    return out


def night_p95(pods, rps, width=8):
    v = []
    for path in NIGHT:
        for row in csv.DictReader(open(path)):
            if int(float(row["replicas"])) == pods and abs(float(row["throughput"]) - rps) <= width:
                v.append(float(row["latency_p95"]))
    return f"{statistics.median(v):.3f} ({len(v)})" if v else "–"


def host_cpu(label, path):
    r = latest(label)
    if not r or not os.path.exists(path):
        return None
    a, b = (r[k][11:] for k in ("start", "end"))
    v = [float(m.group(2)) for m in re.finditer(r"^(\d\d:\d\d:\d\d) non_vm_cpu=([\d.]+)", open(path).read(), re.M)
         if a <= m.group(1) <= b]
    return (statistics.median(v), max(v), len(v)) if v else None


def mmss(s):
    return f"{int(s) // 60}:{int(s) % 60:02d}"


def main():
    global LABELS, REPORT
    suffix = sys.argv[sys.argv.index("--suffix") + 1] if "--suffix" in sys.argv else ""
    if suffix:
        LABELS = tuple(f"{lab}-{suffix}" for lab in BASE)
        REPORT = os.path.join(HERE, "archive", f"pods8_check_{suffix}.md")
    ph = phases()
    runs = {lab: latest(lab) for lab in LABELS}
    L = ["# A47: the 1–8 pod live check (k6/baseline8.js, 1 → 8 → 6 → 4 → 2 → 1, 72 min)", "",
         "Made by `pods8_check_report.py` from recorded files. One run per method, a check, not a campaign.", "",
         "## 1. Per method", "",
         "| | " + " | ".join(LABELS) + " |", "|---|" + "---|" * len(LABELS)]
    keys = [("start", "Start"), ("nfr_violation_s", "NFR violation (s)"), ("errors_pct", "Errors (%)"),
            ("p95_mean", "p95 mean (s)"), ("p95_p99", "p95 p99 (s)"), ("replica_minutes", "Cost (replica-min)"),
            ("correct_prov_pct", "Correctly provisioned (%)"), ("under_prov_s", "Under-provisioned (s)"),
            ("over_prov_s", "Over-provisioned (s)"), ("scale_actions", "Scale actions"), ("unready_s", "Unready (s)"),
            ("on_battery_s", "On battery (s)"), ("incidents", "Agent wakes"), ("llm_calls", "LLM calls")]
    for k, name in keys:
        L.append(f"| {name} | " + " | ".join((runs[lab] or {}).get(k, "–") or "–" for lab in LABELS) + " |")
    agent = runs[LABELS[0]]
    if agent and svm_hpa_log.is_svm_hpa(agent["run_dir"]):
        c = svm_hpa_log.capacity(agent["run_dir"])
        L += ["", f"Agent run: {len(c['requests'])} capacity requests, {len(c['applied'])} applied by the HPA "
                  f"(seconds after the request: {', '.join(str(s) for _, _, s in c['applied'])}), "
                  f"{len(c['not_applied'])} not applied; follow verdicts {c['follow'] or 'none UNSTABLE'}; "
                  f"agent runs {c['agent'] or 'none'}."]
        L += ["", "Capacity requests: " + ", ".join(f"{t} {a}→{b}" for t, a, b in c["requests"])]

    L += ["", "## 2. Per phase: the count needed and the share of time at each count", "",
          "| Phase | Time | Load (rps) | Needed | " + " | ".join(LABELS) + " |", "|---|---|---|---|" + "---|" * len(LABELS)]
    data = {}
    for lab in LABELS:
        r = runs[lab]
        if not r:
            continue
        t0 = datetime.strptime(r["start"], "%Y-%m-%d %H:%M:%S").timestamp()
        data[lab] = (t0, series(r["run_dir"]))
    for a, b, rps, need, kind in ph:
        cells = []
        for lab in LABELS:
            if lab not in data:
                cells.append("–")
                continue
            t0, s = data[lab]
            reps = [int(round(v)) for t, v in s["replicas"].items() if a <= t - t0 < b]
            share = {n: reps.count(n) / len(reps) for n in sorted(set(reps))} if reps else {}
            cells.append(", ".join(f"{'**' if n == need else ''}{n}{'**' if n == need else ''}: {100 * x:.0f}%"
                                   for n, x in share.items()) or "–")
        L.append(f"| {kind} | {mmss(a)}–{mmss(b)} | {rps:.1f} | {need} | " + " | ".join(cells) + " |")

    L += ["", "## 3. The pod-count path (time from the start of k6) and its turns", "",
          "The scenario turns once (at the top, 8 → 6). Any other turn is the count going back and forth.", ""]
    for lab in LABELS:
        if lab not in data:
            continue
        t0, s = data[lab]
        changes, turns = path_of(s["replicas"], t0)
        L.append(f"- **{lab}**: {turns} turn(s); " + ", ".join(f"{mmss(t)} {a}→{b}" for t, a, b in changes))

    L += ["", "## 4. p95 on each plateau (median of its last 2 min, every pod ready; pods: rps → p95)", "",
          "The night column: the healthy ramps of 13/12 night at the same pod count within ±8 rps (median, readings).", ""]
    labs = list(dict.fromkeys(BASE + LABELS))
    pl = {lab: plateau_p95(lab, ph) for lab in labs}
    L += ["| Plateau | Load | " + " | ".join(labs) + " | night |", "|---|---|" + "---|" * (len(labs) + 1)]
    for a, b, rps, need, kind in ph:
        if kind != "plateau" or rps < 250:
            continue
        cells = [", ".join(f"{n}: {x:.0f} → {y:.3f}" for n, (x, y, k) in sorted(pl[lab].get(a, {}).items())) or "–"
                 for lab in labs]
        night = ", ".join(f"{n}: {night_p95(n, rps)}" for n in sorted({n for lab in labs for n in pl[lab].get(a, {})}))
        L.append(f"| {mmss(a)} | {rps:.1f} | " + " | ".join(cells) + f" | {night} |")
    if suffix in HOST_LOGS:
        L += ["", "## 5. The host's CPU outside Docker's VM during each run (% of one core, every 60 s)", ""]
        for lab in LABELS:
            h = host_cpu(lab, HOST_LOGS[suffix])
            L.append(f"- **{lab}**: " + (f"median {h[0]:.1f}%, max {h[1]:.1f}% ({h[2]} samples)" if h else "–"))
    L.append("")
    os.makedirs(os.path.dirname(REPORT), exist_ok=True)
    open(REPORT, "w").write("\n".join(L) + "\n")
    print("\n".join(L))


if __name__ == "__main__":
    main()
