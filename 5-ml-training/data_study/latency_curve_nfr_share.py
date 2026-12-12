#!/usr/bin/env python3
"""
A44, the safe level as a share of the NFR (12/12, the user: "a small test with different NFRs: how would the 70% work").
From the recorded slow ladders only (latency_curve/run1-8.csv: 1 pod 8 ladders, 2-5 pods 3 ladders each, AC steps).

The rule tested: the safe latency level = 70% of the NFR, and the alarm of each pod count is where the p95 reaches it
(the top of the healthy band, as the training sets it today with 0.25 s = 71% of 0.35 s).
For each NFR and pod count N, with the steps and the Firth logistic curves of latency_curve_p_rule.py:
  A(N)  the alarm: the 50% point of "the step's p95 is above 0.7 x NFR" (where the p95 usually reaches the level);
  C(N)  where the NFR usually breaks: the 50% point of "the step breaks the NFR";
  risk  P(a step breaks the NFR) at A(N), from the NFR's curve; and A(N) / C(N).
Reading declared before running: the 70% transfers if the risk at the alarm stays <= 10% (twice the 5% target) at
every pod count for every NFR; it is conservative where the risk is <= 1%. Errors keep their NFR (1%) and never broke
in these ladders, so only latency decides. 300 bootstrap resamples of whole ladders per pod count give each risk's
95% interval (seed 44).
The ladders cover 50%, 70%, then 76%-130% of v15's capacity and stop above p95 1 s: an alarm below 70% or a C above
the last step is outside the data and marked.

Usage (repo root): .venv/bin/python3 5-ml-training/data_study/latency_curve_nfr_share.py
                   -> 5-ml-training/data_study/latency_curve_nfr_share.md
"""
import random
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import latency_curve_p_rule as pr  # noqa: E402

NFRS = (0.30, 0.35, 0.40, 0.50, 0.75, 1.00)
SHARE, LIMIT, BOOT, SEED = 0.70, 0.10, 300, 44
REPORT = Path(__file__).resolve().parent / "latency_curve_nfr_share.md"


def above(s, level):
    return any(s[t] is None or s[t] > level for t in pr.READ_AT)


def risk_at(ab, x):
    a, b = ab
    return float(1 / (1 + np.exp(-(a + b * x))))


def one(lad, nfr):
    """{N: (A, C, risk, lo_rate, hi_rate)} for one NFR on the given ladders."""
    out = {}
    for n in sorted({k[1] for k in lad}):
        ss = [s for k, v in lad.items() if k[1] == n for s in v]
        rates = [s["rate"] for s in ss]
        a_ab = pr.firth(rates, [above(s, SHARE * nfr) for s in ss])
        c_ab = pr.firth(rates, [pr.broke(s, nfr) for s in ss])
        a, c = pr.at(a_ab, 0.5), pr.at(c_ab, 0.5)
        out[n] = (a, c, risk_at(c_ab, a), min(rates), max(rates))
    return out


def main():
    lad = pr.load()
    rng = random.Random(SEED)
    by_n = {}
    for k in lad:
        by_n.setdefault(k[1], []).append(k)
    point = {nfr: one(lad, nfr) for nfr in NFRS}
    boot = {nfr: {n: [] for n in by_n} for nfr in NFRS}
    for _ in range(BOOT):
        pick = {}
        for n, ks in by_n.items():
            for i in range(len(ks)):
                pick[(i, n)] = lad[rng.choice(ks)]
        for nfr in NFRS:
            for n, v in one(pick, nfr).items():
                boot[nfr][n].append(v[2])
    lines = ["# A44: the safe level as 70% of the NFR, on the recorded slow ladders", "",
             "Made by `latency_curve_nfr_share.py`. Ladders (repetition, pods): "
             + ", ".join(f"{r}/{n}" for r, n in lad) + "; AC steps only. A step breaks when any of its three ingress "
             "readings is above the NFR. Alarm A(N) = where the p95 usually reaches 70% of the NFR (50% point); C(N) = "
             "where the NFR usually breaks (50% point); risk = how often a step breaks the NFR at the alarm. Reading "
             f"declared before running: the 70% transfers if the risk stays <= {LIMIT:.0%} at every pod count for every "
             "NFR; conservative where <= 1%. 95% intervals from "
             f"{BOOT} bootstrap resamples of whole ladders (seed {SEED}).", "",
             "## 1. Per NFR and pod count", "",
             "| NFR | Level (70%) | Pods | Alarm A(N), rps | C(N), rps | A / C | Risk at the alarm (95% interval) |",
             "|---|---|---|---|---|---|---|"]
    worst = {}
    for nfr in NFRS:
        for n, (a, c, r, lo, hi) in point[nfr].items():
            note = " (below the ladder's 76% steps)" if a < sorted({s['rate'] for k, v in lad.items() if k[1] == n for s in v})[2] else ""
            note += " (C above the last step)" if c > hi else ""
            l95, h95 = pr.ci(boot[nfr][n])
            lines.append(f"| {nfr:.2f} s | {SHARE * nfr:.3f} s | {n} | {a:.1f}{note} | {c:.1f} | {a / c:.3f} | "
                         f"{r:.1%} ({l95:.1%}–{h95:.1%}) |")
            worst[nfr] = max(worst.get(nfr, 0), r)
    lines += ["", "## 2. Summary", "",
              "| NFR | Level | Risk at the alarm, per pod count 1 / 2 / 3 / 4 / 5 | Worst | Within 10% |",
              "|---|---|---|---|---|"]
    for nfr in NFRS:
        rs = " / ".join(f"{point[nfr][n][2]:.1%}" for n in sorted(point[nfr]))
        lines.append(f"| {nfr:.2f} s | {SHARE * nfr:.3f} s | {rs} | {worst[nfr]:.1%} | "
                     f"{'yes' if worst[nfr] <= LIMIT else 'no'} |")
    ok = all(w <= LIMIT for w in worst.values())
    lines += ["", f"**The 70% transfers by the declared reading: {'yes' if ok else 'no'}.**"]
    lines += ["", "For 0.35 s, the v16 band tops (" + " / ".join(f"{v}" for v in pr.V16_TOP.values()) + " rps) against "
              "the alarm A(N): " + " / ".join(f"{point[0.35][n][0]:.1f}" for n in sorted(point[0.35])) + " rps."]
    # 3. (added after sections 1-2, the user asked what share would be needed): the share of the NFR that the p95 has
    # at the 5% point S(N) of each NFR (median over the ladders of N of the +89 s reading interpolated at S(N)).
    lines += ["", "## 3. The share that the 5% rule would need (added after sections 1-2)", "",
              "The p95 at S(N), the 5% point of each NFR's curve (median over the ladders of N, +89 s reading), as a "
              "share of the NFR.", "",
              "| NFR | p95 at S(N) as % of the NFR, pods 1 / 2 / 3 / 4 / 5 | Median |", "|---|---|---|"]
    for nfr in NFRS:
        shares = []
        for n, (c, s5, _) in pr.curves(lad, nfr).items():
            vals = [v for k, ss in lad.items() if k[1] == n for v in [pr.interp(ss, s5)] if v is not None]
            shares.append(float(np.median(vals)) / nfr if vals else float("nan"))
        lines.append(f"| {nfr:.2f} s | " + " / ".join(f"{x:.0%}" for x in shares) + f" | {float(np.nanmedian(shares)):.0%} |")
    REPORT.write_text("\n".join(lines) + "\n")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
