#!/usr/bin/env python3
"""
Topic 8 follow-up (13/12, the user: "would a 30 s window make the whole system better or not? look and tell me").

Every reading the system uses (throughput, error rate, ingress p95) is a 1-minute Prometheus window (nfr_metrics.WINDOW).
This recomputes, from Prometheus (10-day retention: 3/12 onwards), the same readings with a 30 s window at the same
moments, and compares the two. No load is sent, no LLM call is made. Prometheus scrapes every 10 s, so a 30 s window
holds 3 samples.

  A. The ramp lag (A37's 95th percentile of |up - down| at the same k6 target) on the 6-8 pod healthy collections of
     13/12, with 30 s throughput.
  B. Steady load: every AC step of the slow ladders of 10-13/12 (1-8 pods), read at +60 / +75 / +89 s with 30 s.
     - how often a 30 s reading is above 0.25 s / 0.35 s on steps whose 1 m readings all stayed at or below 0.25 s,
       and how far the throughput reading sits from k6's rate (1 m and 30 s);
     - A44's curves with 30 s readings: A(N) (50% point of "a reading above 0.25 s"), S(N) and C(N) (5% / 50% points
       of "a reading breaks the NFR"), next to the 1 m ones, and the step A(N) - A(N-1) against the 30 s ramp lag.
  C. The v16.1 campaign (6-7/12, every run of llm-v16.1 and hpa): the NFR violation seconds, the seconds above the
     safe level 0.25 s, and in the faults the time from the fault to the first reading that breaks the NFR, 1 m vs 30 s.

  .venv/bin/python3 5-ml-training/data_study/window30_check.py   -> data_study/window30_check.md
"""
import csv
import sys
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(ROOT / "3-ai-agent"))
import latency_curve_p_rule as pr  # noqa: E402
import nfr_metrics as nm  # noqa: E402
import study  # noqa: E402

REPORT = HERE / "window30_check.md"
W = ("1m", "30s")
SAFE, NFR, ERR = nm.SAFE_P95, nm.NFR_P95, nm.NFR_ERRORS

# Where each recorded file starts (its CSV holds clock times only).
LADDERS = {"run1.csv": "2026-12-10", "run2.csv": "2026-12-11", "run3.csv": "2026-12-11", "run4.csv": "2026-12-12",
           "run5.csv": "2026-12-12", "run6.csv": "2026-12-12", "run7.csv": "2026-12-12", "run8.csv": "2026-12-12",
           "p678_run1.csv": "2026-12-12", "p678_run2.csv": "2026-12-12", "p678_run3.csv": "2026-12-13"}
HEALTHY = {"healthy_p678_run1.csv": "2026-12-13", "healthy_p678_run2.csv": "2026-12-13",
           "healthy_p678_run3.csv": "2026-12-13"}
CAMPAIGN = ("2026-12-06 15:00:00", "2026-12-07 08:00:00")


def q(name, window, at):
    return nm._query(nm.queries(window)[name], at)


def stamps(times, day):
    """Clock times of one file, in order, to unix times (a day is added when the clock goes back)."""
    d, prev, out = datetime.strptime(day, "%Y-%m-%d"), None, []
    for t in times:
        c = datetime.strptime(t, "%H:%M:%S").time()
        if prev is not None and c < prev:
            d += timedelta(days=1)
        prev = c
        out.append(datetime.combine(d.date(), c).timestamp())
    return out


def part_a():
    frames = []
    for name, day in HEALTHY.items():
        d = pd.read_csv(HERE / name)
        d["segment"] = d["segment"].fillna("ramp")
        d["collection"] = name
        d["at"] = stamps(d["timestamp"], day)
        d["tp_1m"] = [q("throughput", "1m", t) for t in d["at"]]
        d["tp_30s"] = [q("throughput", "30s", t) for t in d["at"]]
        frames.append(d)
    d = pd.concat(frames, ignore_index=True)
    check = float(np.nanmax(np.abs(d["tp_1m"] - d["throughput"])))
    lag = {}
    for w in W:
        lag[w] = study.ramp_lag(d.assign(throughput=d[f"tp_{w}"]))
    return lag, check


def ladder_steps():
    """Every AC step with its start (calibrated so that the recomputed 1 m p95 at +89 s equals the recorded one)."""
    steps = []
    for name, day in LADDERS.items():
        rows = list(csv.DictReader(open(HERE / "latency_curve" / name)))
        for r, end in zip(rows, stamps([r["time"] for r in rows], day)):
            if r["power"] == "AC":
                steps.append((r, end))
    sample = steps[:: max(1, len(steps) // 25)]
    best = None
    for off in range(88, 97):
        err = [abs((q("latency_p95", "1m", end - off + 89) or 0) - float(r["p95_89"])) for r, end in sample if r["p95_89"]]
        score = float(np.median(err))
        if best is None or score < best[1]:
            best = (off, score)
    return steps, best


def part_b():
    steps, (off, cal) = ladder_steps()
    lad = {w: {} for w in W}
    for r, end in steps:
        start = end - off
        for w in W:
            s = {"rep": int(r["rep"]), "pods": int(r["pods"]), "rate": float(r["rate"])}
            for t in pr.READ_AT:
                if w == "1m":
                    s[t] = float(r[f"p95_{t}"]) if r[f"p95_{t}"] else None
                    s[f"e{t}"] = float(r[f"err_{t}"] or 0)
                    s[f"tp{t}"] = float(r[f"tp_{t}"]) if r[f"tp_{t}"] else None
                else:
                    s[t] = q("latency_p95", w, start + t)
                    s[f"e{t}"] = q("error_rate", w, start + t) or 0.0
                    s[f"tp{t}"] = q("throughput", w, start + t)
            key = (s["rep"], s["pods"])
            lad[w].setdefault(key, []).append(s)
    return {w: {k: sorted(v, key=lambda s: s["rate"]) for k, v in lad[w].items()} for w in W}, off, cal


def a_point(ss, level):
    ab = pr.firth([s["rate"] for s in ss], [any(s[t] is None or s[t] > level for t in pr.READ_AT) for s in ss])
    return pr.at(ab, 0.5)


def curves(lad):
    out = {}
    for n in sorted({k[1] for k in lad}):
        ss = [s for k, v in lad.items() if k[1] == n for s in v]
        ab = pr.firth([s["rate"] for s in ss], [pr.broke(s) for s in ss])
        out[n] = {"A": a_point(ss, SAFE), "S": pr.at(ab, pr.RISK), "C": pr.at(ab, 0.5), "steps": ss}
    return out


def part_c():
    runs = []
    for f in sorted((ROOT / "4-load-testing").glob("results_nfr*.csv")):
        scen = f.stem.replace("results_nfr", "").strip("_") or "baseline"
        for r in csv.DictReader(open(f)):
            if r["label"] in ("llm-v16.1", "hpa") and CAMPAIGN[0] <= r["start"] <= CAMPAIGN[1]:
                runs.append((scen, r))
    out = []
    for scen, r in runs:
        t0 = datetime.strptime(r["start"], "%Y-%m-%d %H:%M:%S").timestamp()
        t1 = datetime.strptime(r["end"], "%Y-%m-%d %H:%M:%S").timestamp()
        row = {"scenario": scen, "label": r["label"], "start": r["start"]}
        for w in W:
            rng = nm.fetch_range(int(t0), int(t1), step=10, window=w)
            p95, err = rng["latency_p95"], rng["error_rate"]
            ts = sorted(p95)
            bad = [t for t in ts if p95[t] > NFR or (err.get(t) or 0) > ERR]
            row[f"viol_{w}"] = 10 * len(bad)
            row[f"safe_{w}"] = 10 * sum(p95[t] > SAFE for t in ts)
            if r.get("fault_at_min"):
                fault = t0 + 60 * float(r["fault_at_min"])
                first = [t for t in bad if t >= fault]
                row[f"detect_{w}"] = (first[0] - fault) if first else None
        out.append(row)
    return pd.DataFrame(out)


def main():
    L = ["# A 30 s window instead of 1 minute: what it would change (13/12)", "",
         "Made by `window30_check.py` from Prometheus (the same moments as the recorded readings, recomputed with a 30 s "
         "window). No load, no LLM call. Prometheus scrapes every 10 s: a 30 s window holds 3 samples.", ""]

    lag, check = part_a()
    L += ["## A. The ramp lag (6–8 pod healthy collections of 13/12)", "",
          f"Check: the recomputed 1 m throughput differs from the recorded one by at most {check:.2f} rps.", "",
          "| Pods | Ramp lag, 1 m | Ramp lag, 30 s |", "|---|---|---|"]
    for n in sorted(lag["1m"]):
        L.append(f"| {n} | {lag['1m'][n]:.1f} | {lag['30s'][n]:.1f} |")

    lad, off, cal = part_b()
    cur = {w: curves(lad[w]) for w in W}
    L += ["", "## B. Steady load: the slow ladders of 10–13/12 (every AC step, 1–8 pods)", "",
          f"Step start = recorded end − {off} s (median gap of the recomputed 1 m p95 at +89 s: {cal * 1000:.1f} ms).", "",
          "On steps whose three 1 m readings all stayed ≤ 0.25 s, the share of 30 s readings above 0.25 s and above "
          "0.35 s:", "",
          "| Pods | Steps | 30 s readings > 0.25 s | 30 s readings > 0.35 s | Median 30 s / 1 m p95 | 95th pct 30 s / 1 m | "
          "Throughput − k6 rate, 95th pct |.|, 1 m / 30 s (rps) |",
          "|---|---|---|---|---|---|---|"]
    for n in sorted(cur["1m"]):
        s1 = cur["1m"][n]["steps"]
        s3 = cur["30s"][n]["steps"]
        idx = [i for i, s in enumerate(s1) if all(s[t] is not None and s[t] <= SAFE for t in pr.READ_AT)]
        v3 = [s3[i][t] for i in idx for t in pr.READ_AT if s3[i][t] is not None]
        ratio = [s3[i][t] / s1[i][t] for i in idx for t in pr.READ_AT if s3[i][t] and s1[i][t]]
        tp = {w: [abs(ss[i][f"tp{t}"] - ss[i]["rate"]) for i in idx for t in pr.READ_AT if ss[i][f"tp{t}"] is not None]
              for w, ss in (("1m", s1), ("30s", s3))}
        L.append(f"| {n} | {len(idx)} | {np.mean([v > SAFE for v in v3]):.1%} | {np.mean([v > NFR for v in v3]):.1%} | "
                 f"{np.median(ratio):.2f} | {np.percentile(ratio, 95):.2f} | "
                 f"{np.percentile(tp['1m'], 95):.1f} / {np.percentile(tp['30s'], 95):.1f} |")
    L += ["", "A44's curves with each window (A = 50% point of «a reading above 0.25 s»; S, C = 5% / 50% points of «a "
          "reading breaks the NFR»):", "",
          "| Pods | A 1 m | A 30 s | S 1 m | S 30 s | C 1 m | C 30 s | Step A 30 s | Ramp lag 30 s | Step ≥ lag |",
          "|---|---|---|---|---|---|---|---|---|---|"]
    for n in sorted(cur["1m"]):
        a1, a3 = cur["1m"][n], cur["30s"][n]
        st = None if n == 1 else a3["A"] - cur["30s"][n - 1]["A"]
        lg = lag["30s"].get(n)
        L.append(f"| {n} | {a1['A']:.1f} | {a3['A']:.1f} | {a1['S']:.1f} | {a3['S']:.1f} | {a1['C']:.1f} | "
                 f"{a3['C']:.1f} | {'–' if st is None else f'{st:+.1f}'} | {'–' if lg is None else f'{lg:.1f}'} | "
                 f"{'–' if st is None or lg is None else ('yes' if st >= lg else '**no**')} |")

    c = part_c()
    L += ["", "## C. The v16.1 campaign (6–7/12): the same runs read with each window", "",
          "| Scenario | Method | Runs | NFR violation 1 m (s) | NFR violation 30 s (s) | Above 0.25 s, 1 m (s) | "
          "Above 0.25 s, 30 s (s) | Fault → first breach, 1 m (s) | 30 s (s) |", "|---|---|---|---|---|---|---|---|---|"]
    for (scen, label), g in c.groupby(["scenario", "label"]):
        det = lambda w: ("–" if f"detect_{w}" not in g or g[f"detect_{w}"].isna().all()
                         else " / ".join("–" if pd.isna(x) else f"{x:.0f}" for x in g[f"detect_{w}"]))
        L.append(f"| {scen} | {label} | {len(g)} | {' / '.join(str(x) for x in g['viol_1m'])} | "
                 f"{' / '.join(str(x) for x in g['viol_30s'])} | {' / '.join(str(x) for x in g['safe_1m'])} | "
                 f"{' / '.join(str(x) for x in g['safe_30s'])} | {det('1m')} | {det('30s')} |")
    L.append("")
    REPORT.write_text("\n".join(L) + "\n")
    print("\n".join(L))


if __name__ == "__main__":
    main()
