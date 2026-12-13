#!/usr/bin/env python3
"""
A46 (topic 8, the system up to 8 pods): the report of the night of 12-13/12, with the readings declared in A46 before
the data. From recorded files only (run it after pods8_queue.sh has ended: the bootstrap loads the CPU).

  1. The capacity table for 1-8 pods (capacity_discovery.py's rules, 3 runs each): 1-5 = capacity_table.json (v15),
     6-8 = capacity_runs/p678_mean.json; the step safe(N) - safe(N-1) and the safe rate per pod.
  2. A44's second rule on every slow ladder (latency_curve/run1-9.csv for 1-5 pods, p678_run1-3.csv for 6-8): per pod
     count a Firth logistic of P(step breaks the NFR) against load; C(N) = 50% point ("where it usually breaks"), S(N) =
     5% point ("where the system reacts"); 95% intervals from 2000 bootstrap resamples of whole ladders (seed 44).
  3. R2: the N-th pod adds capacity when the 95% interval of C(N) lies wholly above the point C(N-1); "not shown" when
     it does not.
  4. The ramp lag per count (A37's study.ramp_lag: the 95th percentile of |up - down| at the same k6 target): 1-5 from
     data_study/healthy_run1-3.csv (A37), 6-8 from healthy_p678_run1-3.csv.
  5. R1: count N separates from N-1 by load when the step safe(N) - safe(N-1) >= the ramp lag of N; otherwise no
     deadband fits between the noise and the step, and the useful maximum is N-1.
  6. For the overlap decision that follows (not a reading): v16's d0.5 bands extended to 8 pods (bottom(N) = safe(N-1)
     - 0.5 x safe(1)), which pairs N, N+2 would both be healthy, and the window [lag, step] a deadband must fit in.
  7. Added after the data (13/12, not declared in A46): the 0.25 s point from the slow ladders, A(N) = the 50% point of
     "a reading of the step is above 0.25 s" (Firth, as in latency_curve_nfr_share.py), with 300 bootstrap resamples of
     whole ladders (seed 44), next to the capacity table. Why: capacity_discovery's grid step grows with N (3.75 x N rps,
     26.25 at 7 pods), as large as the step it must resolve at 6-8 pods.

  .venv/bin/python3 5-ml-training/data_study/pods8_report.py   -> data_study/pods8_report.md
"""
import csv
import json
import random
import sys
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
ML = HERE.parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(ML))
import latency_curve_p_rule as pr  # noqa: E402
import study  # noqa: E402

REPORT = HERE / "pods8_report.md"
PODS = range(1, 9)


def capacity():
    t = {int(k): v for k, v in json.loads((ML / "capacity_table.json").read_text()).items()}
    m = {int(k): v for k, v in json.loads((ML / "capacity_runs" / "p678_mean.json").read_text()).items()}
    out = {}
    for n in PODS:
        v = t.get(n) or m[n]
        out[n] = {"safe": v["max_safe_rps"], "limit": v["slo_limit_rps"],
                  "runs": v["runs"]["max_safe_rps"], "limits": v["runs"]["slo_limit_rps"]}
    return out


def ladders():
    lad = pr.load()                                      # A44: run1-9.csv, 1-5 pods
    for path in sorted((HERE / "latency_curve").glob("p678_run[0-9].csv")):
        for r in csv.DictReader(open(path)):
            if r["power"] != "AC":
                continue
            s = {"rep": int(r["rep"]), "pods": int(r["pods"]), "rate": float(r["rate"]), "time": r["time"]}
            for t in pr.READ_AT:
                s[t] = float(r[f"p95_{t}"]) if r[f"p95_{t}"] else None
                s[f"e{t}"] = float(r[f"err_{t}"] or 0)
            lad.setdefault((s["rep"], s["pods"]), []).append(s)
    return {k: sorted(v, key=lambda s: s["rate"]) for k, v in sorted(lad.items())}


def healthy(pattern):
    out = []
    for f in sorted(HERE.glob(pattern)):
        d = pd.read_csv(f)
        d["collection"] = f.stem
        d["segment"] = d["segment"].fillna("ramp")
        out.append(d)
    return pd.concat(out, ignore_index=True) if out else pd.DataFrame()


def above(s, level):
    return any(s[t] is None or s[t] > level for t in pr.READ_AT)


def a_points(lad, level=0.25):
    out = {}
    for n in sorted({k[1] for k in lad}):
        ss = [s for k, v in lad.items() if k[1] == n for s in v]
        out[n] = pr.at(pr.firth([s["rate"] for s in ss], [above(s, level) for s in ss]), 0.5)
    return out


def safe_from_ladders(lad, boot=300, seed=44):
    """Section 7 (after the data): A(N) and its 95% interval from a bootstrap of whole ladders."""
    a = a_points(lad)
    rng = random.Random(seed)
    by_n = {}
    for k in lad:
        by_n.setdefault(k[1], []).append(k)
    draws = []
    for _ in range(boot):
        pick = {}
        for n, ks in by_n.items():
            for i in range(len(ks)):
                pick[(i, n)] = lad[rng.choice(ks)]
        draws.append(a_points(pick))
    return a, {n: pr.ci([d[n] for d in draws]) for n in a}


def main():
    cap = capacity()
    lad = ladders()
    est = pr.curves(lad)
    by_n, draws = pr.bootstrap(lad)
    lag = {}
    for pattern in ("healthy_run[0-9].csv", "healthy_p678_run[0-9].csv"):
        d = healthy(pattern)
        if not d.empty:
            lag.update({n: v for n, v in study.ramp_lag(d).items() if v is not None})

    L = ["# A46: the system up to 8 pods, the measurements of 12-13/12", "",
         "Made by `pods8_report.py` from recorded files. The readings R1 and R2 were written in A46 before the data.", "",
         "## 1. Capacity table (capacity_discovery.py's rules, 3 runs per count)", "",
         "| Pods | Safe (mean) | Runs | Per pod | Step from N−1 | Breaks 0.35 s (mean) | Runs |", "|---|---|---|---|---|---|---|"]
    for n in PODS:
        step = "–" if n == 1 else f"{cap[n]['safe'] - cap[n - 1]['safe']:+.1f}"
        L.append(f"| {n} | {cap[n]['safe']:.1f} | {' / '.join(f'{x:g}' for x in cap[n]['runs'])} | "
                 f"{cap[n]['safe'] / n:.1f} | {step} | {cap[n]['limit']:.1f} | "
                 f"{' / '.join('–' if x is None else f'{x:g}' for x in cap[n]['limits'])} |")

    L += ["", "## 2. The slow ladders, A44's second rule", "",
          "| Pods | Ladders | Steps (broken) | C(N), 50% (95% interval) | S(N), 5% (95% interval) | C(N) per pod | S / C |",
          "|---|---|---|---|---|---|---|"]
    cci = {n: pr.ci([d[n][0] for d in draws]) for n in est}
    sci = {n: pr.ci([d[n][1] for d in draws]) for n in est}
    for n in sorted(est):
        c, s_, p = est[n]
        ss = [s for k, v in lad.items() if k[1] == n for s in v]
        L.append(f"| {n} | {len(by_n[n])} | {len(ss)} ({sum(pr.broke(x) for x in ss)}) | {c:.1f} "
                 f"({cci[n][0]:.1f}–{cci[n][1]:.1f}) | {s_:.1f} ({sci[n][0]:.1f}–{sci[n][1]:.1f}) | {c / n:.1f} | {p:.3f} |")

    L += ["", "## 3. R2: does the N-th pod add capacity?", "",
          "Declared: yes when the 95% interval of C(N) lies wholly above the point C(N−1); otherwise «not shown».", "",
          "| N | C(N−1) | C(N) (95% interval) | Gain | Verdict |", "|---|---|---|---|---|"]
    for n in sorted(est):
        if n == 1 or n - 1 not in est:
            continue
        gain = est[n][0] - est[n - 1][0]
        v = "adds" if cci[n][0] > est[n - 1][0] else "not shown"
        L.append(f"| {n} | {est[n - 1][0]:.1f} | {est[n][0]:.1f} ({cci[n][0]:.1f}–{cci[n][1]:.1f}) | {gain:+.1f} | "
                 f"{'**' + v + '**' if n >= 6 else v} |")

    L += ["", "## 4–5. Ramp lag and R1: does count N separate from N−1 by load?", "",
          "Declared: yes when the step safe(N) − safe(N−1) (section 1) is at least the ramp lag of N.", "",
          "| N | Step safe(N) − safe(N−1) | Ramp lag of N (95th pct) | Verdict | For reference: S(N) − S(N−1) |",
          "|---|---|---|---|---|"]
    useful = 8
    for n in range(2, 9):
        step = cap[n]["safe"] - cap[n - 1]["safe"]
        lg = lag.get(n)
        ok = None if lg is None else step >= lg
        if ok is False and useful == 8:
            useful = n - 1
        sstep = est[n][1] - est[n - 1][1] if n in est and n - 1 in est else None
        L.append(f"| {n} | {step:+.1f} | {'–' if lg is None else f'{lg:.1f}'} | "
                 f"{'–' if ok is None else ('separates' if ok else '**does not separate**')} | "
                 f"{'–' if sstep is None else f'{sstep:+.1f}'} |")
    L += ["", f"By R1 the useful maximum is **{useful} pods**" + (" (every step separates)." if useful == 8 else "."), ""]

    L += ["## 6. For the overlap decision (not a reading)", "",
          "v16's overlap d0.5 extended: bottom(N) = safe(N−1) − 0.5 × safe(1) = safe(N−1) − "
          f"{0.5 * cap[1]['safe']:.1f} rps.", "",
          "| Pods | Band with d0.5 (rps) | Deadband to N+1 | Window [lag(N+1), step to N+1] |", "|---|---|---|---|"]
    bands = {1: (1.0, cap[1]["safe"])}
    for n in range(2, 9):
        bands[n] = (cap[n - 1]["safe"] - 0.5 * cap[1]["safe"], cap[n]["safe"])
    for n in PODS:
        lo, hi = bands[n]
        if n < 8:
            dead = hi - bands[n + 1][0]
            step = cap[n + 1]["safe"] - hi
            lg = lag.get(n + 1)
            win = f"[{'–' if lg is None else f'{lg:.1f}'}, {step:.1f}]" + ("" if lg is None or lg <= step else " empty")
        L.append(f"| {n} | {lo:.1f}–{hi:.1f} | {'–' if n == 8 else f'{dead:.1f}'} | {'–' if n == 8 else win} |")
    pairs = [f"{n}&{n + 2}" for n in range(1, 7) if bands[n + 2][0] <= bands[n][1]]
    L += ["", f"Pairs N, N+2 both healthy with d0.5: {', '.join(pairs) if pairs else 'none'}.", ""]
    a, a_ci = safe_from_ladders(lad)
    L += ["## 7. After the data (not declared): the 0.25 s point from the slow ladders", "",
          "A(N) = the 50% point of «a reading of the step is above 0.25 s» (Firth, every step of the count's ladders), "
          "95% interval from 300 bootstrap resamples of whole ladders. The capacity grid's step is 3.75 × N rps "
          "(26.25 at 7 pods).", "",
          "| Pods | A(N) (95% interval) | Safe in the table | A − table | Step A(N) − A(N−1) | Ramp lag of N | "
          "Step ≥ lag |", "|---|---|---|---|---|---|---|"]
    for n in sorted(a):
        st = None if n == 1 else a[n] - a[n - 1]
        lg = lag.get(n)
        L.append(f"| {n} | {a[n]:.1f} ({a_ci[n][0]:.1f}–{a_ci[n][1]:.1f}) | {cap[n]['safe']:.1f} | "
                 f"{a[n] - cap[n]['safe']:+.1f} | {'–' if st is None else f'{st:+.1f}'} | "
                 f"{'–' if lg is None else f'{lg:.1f}'} | "
                 f"{'–' if st is None or lg is None else ('yes' if st >= lg else '**no**')} |")
    L.append("")
    REPORT.write_text("\n".join(L) + "\n")
    print("\n".join(L))


if __name__ == "__main__":
    main()
