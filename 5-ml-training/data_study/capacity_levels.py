#!/usr/bin/env python3
"""
The capacity table for another safe p95 level, from the three recorded capacity runs of v15 (A35; the supervisors'
meeting: "train ~5% below the NFR, with latency the only thing that breaks; 3 experiments and the mean"; A37).

capacity_discovery.py's own rule, replayed on the recorded steps: a step whose reading misses the level is repeated,
only a confirmed miss counts, safe = the highest good rate before the first confirmed miss. The real runs repeated
every step above 0.25 s and stopped at the 0.35 s limit, so for a higher level a run's value is exact when its ladder
reaches the level's own first confirmed miss, and a lower bound (">=") when the run stopped at the limit first.
Also, per level: how many of the 15 (run, pod count) safe rates had a 90 s reading above the NFR itself at that rate
or below it ("NFR broken at a safe rate").

  python3 5-ml-training/data_study/capacity_levels.py   -> data_study/capacity_levels.json / .md
"""
import csv
import json
import statistics
from pathlib import Path

ML = Path(__file__).resolve().parent.parent
OUT = Path(__file__).resolve().parent / "capacity_levels"
RUNS = {
    1: ("pod_sizing/scale_750m_20261122_2131_steps.csv", lambda r: r["phase"] == "ladder"),
    2: ("capacity_runs/run2_log.csv", lambda r: True),
    3: ("capacity_runs/run3_log.csv", lambda r: True),
}
LEVELS = [0.25, 0.30, 0.3325]   # v15's safe level; between; 5% below the 0.35 s objective
NFR_P95, SAFE_ERR, PODS = 0.35, 0.001, range(1, 6)


def steps(run):
    path, keep = RUNS[run]
    by = {}
    for r in csv.DictReader(open(ML / path)):
        if not keep(r):
            continue
        n, rate = int(float(r["replicas"])), float(r["rate"])
        groups = by.setdefault(n, [])
        if groups and groups[-1][0] == rate:
            groups[-1][1].append((float(r["latency_p95"]), float(r["error_rate"])))
        else:
            groups.append((rate, [(float(r["latency_p95"]), float(r["error_rate"]))]))
    return by


def safe_rate(groups, level):
    ok = lambda x: x[0] <= level and x[1] <= SAFE_ERR
    safe = None
    for rate, readings in groups:
        first = readings[0]
        decisive = first if ok(first) or len(readings) == 1 else readings[1]
        if ok(decisive):
            safe = rate
        else:
            return safe, True
    return safe, False


def main():
    table, lines = {}, ["# The capacity table for another safe p95 level (A37)", "",
                        "From the three capacity runs of v15 (`capacity_runs/`, the pod-size run of 22/11 as run 1), with "
                        "`capacity_discovery.py`'s rule. `≥`: the real run stopped at the 0.35 s limit first.", ""]
    data = {run: steps(run) for run in RUNS}
    for level in LEVELS:
        table[level] = {}
        lines += [f"## Safe level p95 ≤ {level} s", "", "| Pods | Run 1 | Run 2 | Run 3 | Mean | Limit 0.35 s (mean) | "
                  "NFR broken at a safe rate |", "|---|---|---|---|---|---|---|"]
        broken_total = 0
        for n in PODS:
            vals, exact, broke = [], [], []
            for run in RUNS:
                safe, ex = safe_rate(data[run][n], level)
                vals.append(safe)
                exact.append(ex)
                readings = [p for rate, rd in data[run][n] if rate <= safe for p, _ in rd]
                broke.append(any(p > NFR_P95 for p in readings))
            broken_total += sum(broke)
            limits = [r for r in (json.loads((ML / "capacity_table.json").read_text())[str(n)]["runs"]["slo_limit_rps"])]
            table[level][n] = {"runs": vals, "exact": exact, "mean": round(statistics.mean(vals), 1),
                               "nfr_broken_at_safe": broke}
            cell = lambda v, e, b: f"{'' if e else '≥'}{v}{' (NFR broken)' if b else ''}"
            lines.append(f"| {n} | " + " | ".join(cell(v, e, b) for v, e, b in zip(vals, exact, broke))
                         + f" | {statistics.mean(vals):.1f} | {statistics.mean(limits):.1f} | {sum(broke)}/3 |")
        lines += ["", f"NFR broken at a safe rate: **{broken_total} of 15**.", ""]
        table[level]["nfr_broken_total"] = broken_total
    lines += ["## The steps around the knee (rate: the p95 of each 90 s reading)", ""]
    for n in PODS:
        for run in RUNS:
            lines.append(f"- {n} pod(s), run {run}: " + "; ".join(
                f"{rate:g}: {', '.join(f'{p:.3f}' for p, _ in rd)}" for rate, rd in data[run][n][-5:]))
    OUT.with_suffix(".json").write_text(json.dumps({str(k): v for k, v in table.items()}, indent=2))
    OUT.with_suffix(".md").write_text("\n".join(lines) + "\n")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
