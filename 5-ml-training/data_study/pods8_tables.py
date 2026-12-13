#!/usr/bin/env python3
"""
Topic 8 (12/12, the system up to 8 pods; design_decisions.md A46): the small tables the night queue needs between its
stages (pods8_queue.sh). No measurement here.

  seed   capacity_runs/p678_seed.json: the 6-8 pod safe rates of the pod-size run of 22/11
         (pod_sizing/scale_750m_20261122_2131_summary.json), only as the warm start of the first capacity run, as v15's
         repeated runs started from run 1.
  mean   capacity_runs/p678_mean.json from capacity_runs/p678_run{1,2,3}.json and their step logs, as
         capacity_discovery.py --combine does (the mean of max_safe_rps and slo_limit_rps per count), plus, as A37's
         capacity_levels.py does, the safe rate at p95 <= 0.3325 s replayed on each run's steps (a step that misses the
         level counts only if its repeat misses too). Prints the starts and tops of the healthy collections, a superset
         of every overlap candidate as in A37: start(N) = min(0.7 x safe(N-1), safe(N-1) - 0.5 x safe(1)) (r0.7 and
         d0.5, the lowest candidate bottoms of A37), top(N) = max(safe at 0.3325 s, safe at 0.25 s); safe(1..5) from
         capacity_table.json.

  table8 5-ml-training/capacity_table_8pods.json (A47, 13/12): the capacity table of the 1-8 pod check, read through
         AIOPS_CAPACITY_TABLE: 1-5 = capacity_table.json as it is; 6-8: max_safe_rps = the slow ladders' A(N) (the
         table A47 trained on, data_study/train8.json), slo_limit_rps = capacity_discovery's mean (p678_mean.json);
         the procedure's safe rates and the ladders' C(N) are kept next to them.

  .venv/bin/python3 5-ml-training/data_study/pods8_tables.py seed|mean|table8 [--runs 1,2,3]
  .venv/bin/python3 5-ml-training/data_study/pods8_tables.py check   -> the 0.3325 s replay on v15's runs 2-3 (1-5 pods)
"""
import argparse
import csv
import json
import statistics
import sys
from pathlib import Path

ML = Path(__file__).resolve().parent.parent
RUNS_DIR = ML / "capacity_runs"
PODS = (6, 7, 8)
LEVEL, SAFE_ERR = 0.3325, 0.001


def seed():
    s = json.loads((ML / "pod_sizing" / "scale_750m_20261122_2131_summary.json").read_text())
    out = {str(n): {"max_safe_rps": s[str(n)]["max_safe_rps"], "slo_limit_rps": s[str(n)]["slo_limit_rps"],
                    "source": "pod_sizing/scale_750m_20261122_2131 (one ladder; 8 pods: the script's 350 rps cap)"}
           for n in PODS}
    (RUNS_DIR / "p678_seed.json").write_text(json.dumps(out, indent=2))
    print(json.dumps(out, indent=2))


def steps(log):
    """{pods: [(rate, [(p95, err), ...]), ...]} in the order measured; a repeated step is one group."""
    by = {}
    for r in csv.DictReader(open(log)):
        n, rate = int(float(r["replicas"])), float(r["rate"])
        p95 = float(r["latency_p95"]) if r.get("latency_p95") not in ("", None) else float("inf")
        err = float(r["error_rate"]) if r.get("error_rate") not in ("", None) else 1.0
        g = by.setdefault(n, [])
        if g and g[-1][0] == rate:
            g[-1][1].append((p95, err))
        else:
            g.append((rate, [(p95, err)]))
    return by


def safe_at(groups, level=LEVEL):
    """(safe rate, exact): capacity_levels.py's replay; exact = False when the run stopped before missing the level."""
    ok = lambda x: x[0] <= level and x[1] <= SAFE_ERR
    safe = None
    for rate, readings in groups:
        decisive = readings[0] if ok(readings[0]) or len(readings) == 1 else readings[1]
        if ok(decisive):
            safe = rate
        else:
            return safe, True
    return safe, False


def mean(runs):
    tables = {r: json.loads((RUNS_DIR / f"p678_run{r}.json").read_text()) for r in runs}
    logs = {r: steps(RUNS_DIR / f"p678_run{r}_log.csv") for r in runs}
    out = {}
    for n in PODS:
        safe = [tables[r][str(n)]["max_safe_rps"] for r in runs if tables[r].get(str(n), {}).get("max_safe_rps")]
        lim = []
        for r in runs:
            v = tables[r].get(str(n), {}).get("slo_limit_rps")
            if v is None and logs[r].get(n):     # never confirmed a break: the last rate measured, a lower bound
                v = logs[r][n][-1][0]
            if v is not None:
                lim.append(v)
        top = [safe_at(logs[r][n]) for r in runs if logs[r].get(n)]
        out[str(n)] = {"max_safe_rps": round(statistics.mean(safe), 1), "slo_limit_rps": round(statistics.mean(lim), 1),
                       "safe_03325_rps": round(statistics.mean(v for v, _ in top if v is not None), 1),
                       "runs": {"max_safe_rps": safe, "slo_limit_rps": lim,
                                "safe_03325_rps": [v for v, _ in top], "safe_03325_exact": [e for _, e in top]}}
    (RUNS_DIR / "p678_mean.json").write_text(json.dumps(out, indent=2))
    cap = {int(k): v["max_safe_rps"] for k, v in json.loads((ML / "capacity_table.json").read_text()).items()}
    cap.update({n: out[str(n)]["max_safe_rps"] for n in PODS})
    starts = [round(min(0.7 * cap[n - 1], cap[n - 1] - 0.5 * cap[1]), 1) for n in PODS]
    tops = [round(max(out[str(n)]["safe_03325_rps"], out[str(n)]["max_safe_rps"]), 1) for n in PODS]
    print(json.dumps(out, indent=2), file=sys.stderr)
    print(f"STARTS={','.join(map(str, starts))}")
    print(f"TOPS={','.join(map(str, tops))}")


def table8():
    t = json.loads((ML / "capacity_table.json").read_text())
    m = json.loads((RUNS_DIR / "p678_mean.json").read_text())
    trained = json.loads((ML / "data_study" / "train8.json").read_text())["table"]
    out = {k: v for k, v in t.items() if int(k) <= 5}
    for n in PODS:
        out[str(n)] = {"max_safe_rps": float(trained[str(n)]), "slo_limit_rps": m[str(n)]["slo_limit_rps"],
                       "source": "max_safe_rps: the slow ladders' A(N) (pods8_report.md section 7, A46/A47); "
                                 "slo_limit_rps: capacity_discovery's mean of 3 runs (p678_mean.json)",
                       "capacity_discovery_safe_rps": m[str(n)]["max_safe_rps"], "runs": m[str(n)]["runs"]}
    (ML / "capacity_table_8pods.json").write_text(json.dumps(out, indent=2) + "\n")
    print({n: (v["max_safe_rps"], v["slo_limit_rps"]) for n, v in out.items()})


def check():
    for r in (2, 3):
        by = steps(RUNS_DIR / f"run{r}_log.csv")
        print(f"run {r}:", {n: safe_at(by[n]) for n in sorted(by)})
    lv = json.loads((ML / "data_study" / "capacity_levels.json").read_text())
    print("capacity_levels.json 0.3325:", {n: v["runs"][1:] for n, v in lv[str(LEVEL)].items() if n.isdigit()})


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("what", choices=["seed", "mean", "check", "table8"])
    ap.add_argument("--runs", default="1,2,3")
    a = ap.parse_args()
    {"seed": seed, "check": check, "table8": table8, "mean": lambda: mean([int(x) for x in a.runs.split(",")])}[a.what]()
