#!/usr/bin/env python3
"""
The safe level as a share of capacity (topic 5 of the supervisors' meeting of 7/12: "the 0.25 s as a percentage, so
that another NFR, e.g. 0.5 s, gets its own level automatically"; analysis of 10/12, no decision yet).

Reads only recorded data (no cluster, no LLM):
  1. the three capacity runs of v15 (capacity_levels.steps): where today's 0.25 s level sits as a share of the load
     where the NFR (0.35 s) breaks, per run and pod count, and the last 90 s step with no reading above the NFR;
  2. the three healthy collections of A37 (healthy_run{1,2,3}.csv): the ingress p95 by share of that load;
  3. the capacity runs again: the p95 at p x that load, for a few p;
  4. the scale-ups of the v16 / v16.1 normal-load runs (controller.log): the time from the capacity request to the new
     pod ready in the readings, and the highest p95 from the request to 60 s after it.

  python3 5-ml-training/data_study/safe_fraction.py   -> data_study/safe_fraction.md
"""
import csv
import re
import statistics as st
from pathlib import Path

import numpy as np

import capacity_levels as cl

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
LT = ROOT / "4-load-testing"
NFR = 0.35
SHARES = (0.80, 0.85, 0.87, 0.90, 0.93)
BINS = [(0, .3), (.3, .5), (.5, .7), (.7, .8), (.8, .85), (.85, .9), (.9, .95), (.95, 1.0)]
READING = re.compile(r"rps: ([\d.]+) .*p95: ([\d.]+)s, errors: ([\d.]+)%, replicas: (\d+) \(ready (\d+)\)")
REQUEST = re.compile(r"\[(\d\d:\d\d:\d\d)\] Capacity: ([\d.]+) rps .* (\d) -> (\d) requested")


def breaks():
    """The load where the NFR breaks, per pod count: the mean of the 3 runs (capacity_discovery's slo_limit_rps)."""
    import json
    per = {}
    for r in (1, 2, 3):
        d = json.load(open(cl.ML / f"capacity_runs/run{r}.json"))
        for n in cl.PODS:
            per.setdefault(n, []).append(d[str(n)]["slo_limit_rps"])
    return {n: st.mean(v) for n, v in per.items()}, per


def section_capacity(L, per, out):
    out += ["## 1. Today's 0.25 s as a share of the load where the NFR breaks (capacity runs)", "",
            "| Pods | Breaks at (runs 1/2/3, mean) | Safe at 0.25 s, share of the mean break (runs 1/2/3) | "
            "Last step with no reading > 0.35 s, share |", "|---|---|---|---|"]
    shares, clean = [], []
    for n in cl.PODS:
        s25, last = [], []
        for r in (1, 2, 3):
            g = cl.steps(r)[n]
            safe, _ = cl.safe_rate(g, 0.25)
            first_bad = next((rate for rate, rd in g if any(p > NFR or e > 0.01 for p, e in rd)), None)
            ok = [rate for rate, _ in g if first_bad is None or rate < first_bad]
            s25.append(safe / L[n])
            last.append(max(ok) / L[n])
        shares += s25
        clean.append(min(last))
        out.append(f"| {n} | {' / '.join(f'{x:.1f}' for x in per[n])}, **{L[n]:.1f}** | "
                   f"{' / '.join(f'{x:.0%}' for x in s25)} | {' / '.join(f'{x:.1%}' for x in last)} |")
    out += ["", f"- Today's level as a share of capacity: mean {st.mean(shares):.1%}, range "
            f"{min(shares):.1%}–{max(shares):.1%} (15 run × pod count).",
            f"- The strictest last clean step: {min(clean):.1%} of capacity (the ladder's resolution: one step is "
            "5–6% of capacity).", ""]


def section_curve(L, out):
    rows = []
    for r in (1, 2, 3):
        for x in csv.DictReader(open(HERE / f"healthy_run{r}.csv")):
            n = int(float(x["replicas"]))
            if n in L and int(float(x["ready_replicas"])) == n:
                rows.append((n, float(x["throughput"]) / L[n], float(x["latency_p95"])))
    out += ["## 2. The ingress p95 by share of capacity (3 healthy collections, 15 s readings on ramps)", "",
            "| Share of capacity | All pods: median p95 | 90th pct | Readings > 0.35 s | n |", "|---|---|---|---|---|"]
    for lo, hi in BINS:
        v = sorted(p for _, f, p in rows if lo <= f < hi)
        if v:
            out.append(f"| {lo:.0%}–{hi:.0%} | {st.median(v):.3f} | {v[int(.9 * len(v))]:.3f} | "
                       f"{sum(p > NFR for p in v)} | {len(v)} |")
    out += ["", "(Throughput is a 1 m rate, so on a ramp it lags the target: the shares are approximate.)", ""]


def section_p95_at_share(L, out):
    out += ["## 3. The p95 at p × capacity (capacity runs, interpolated between 90 s steps)", "",
            "| p | Median over run × pod count | Min | Max | n |", "|---|---|---|---|---|"]
    for p in SHARES:
        v = []
        for r in (1, 2, 3):
            for n in cl.PODS:
                g = cl.steps(r)[n]
                x = [rate for rate, _ in g]
                y = [st.mean(q for q, _ in rd) for _, rd in g]
                if p * L[n] <= x[-1]:
                    v.append(float(np.interp(p * L[n], x, y)))
        out.append(f"| {p:.2f} | {st.median(v):.3f} | {min(v):.3f} | {max(v):.3f} | {len(v)} |")
    out.append("")


def sec(t):
    return int(t[:2]) * 3600 + int(t[3:5]) * 60 + int(t[6:8])


def section_reaction(out):
    out += ["## 4. Scale-ups of v16 / v16.1 on normal load (time to a new pod; the p95 meanwhile)", "",
            "| Label | Run | Step | rps at the request | New pod ready in the readings | Highest p95, request → +60 s "
            "after ready |", "|---|---|---|---|---|---|"]
    ready_all, peak = [], {}
    for row in csv.DictReader(open(LT / "results_nfr.csv")):
        if row["label"] not in ("llm-v16", "llm-v16.1"):
            continue
        run = row["run_dir"].split("/")[-1]
        lines = (LT / run / "controller.log").read_text().splitlines()
        reads = []
        for i, line in enumerate(lines):
            m = READING.search(line)
            mt = re.match(r"\[(\d\d:\d\d:\d\d)\]", lines[i + 1]) if m and i + 1 < len(lines) else None
            if m and mt:
                reads.append((sec(mt.group(1)), float(m.group(2)), int(m.group(5))))
        for line in lines:
            m = REQUEST.match(line)
            if not m or int(m.group(4)) <= int(m.group(3)):
                continue
            t0, b = sec(m.group(1)), int(m.group(4))
            after = [(t, p, rd) for t, p, rd in reads if 0 <= (t - t0) % 86400 <= 240]
            ready = next(((t - t0) % 86400 for t, _, rd in after if rd >= b), None)
            top = max(p for t, p, _ in after if (t - t0) % 86400 <= ready + 60)
            ready_all.append(ready)
            peak.setdefault(row["label"], []).append(top)
            out.append(f"| {row['label']} | {run} | {m.group(3)}→{b} | {float(m.group(2)):.1f} | +{ready} s | "
                       f"{top:.3f} |")
    out += ["", f"- Request → new pod ready: median {st.median(ready_all):.0f} s, range {min(ready_all)}–"
            f"{max(ready_all)} s ({len(ready_all)} scale-ups; readings every 10 s, kube-state-metrics lag included)."]
    for label, v in peak.items():
        out.append(f"- {label}: highest p95 in that time, median {st.median(v):.3f} s, max {max(v):.3f} s "
                   f"({len(v)} scale-ups).")
    out.append("")


def main():
    L, per = breaks()
    out = ["# The safe level as a share of capacity (topic 5, analysis of 10/12)", "",
           "Capacity = the load where N pods break the 0.35 s NFR (`capacity_discovery.py`'s `slo_limit_rps`, the mean "
           "of the 3 runs of v15). Made by `safe_fraction.py` from recorded data only.", ""]
    section_capacity(L, per, out)
    section_curve(L, out)
    section_p95_at_share(L, out)
    section_reaction(out)
    (HERE / "safe_fraction.md").write_text("\n".join(out))
    print("\n".join(out))


if __name__ == "__main__":
    main()
