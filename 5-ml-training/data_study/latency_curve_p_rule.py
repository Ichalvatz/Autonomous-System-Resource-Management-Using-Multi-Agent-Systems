#!/usr/bin/env python3
"""
A44's second rule (12/12, written before repetitions 4-7 ran): a p that does not fall as ladders are added.

The first rule's p ("the largest share where no step of any ladder broke the NFR") is the worst of all ladders, so it
can only fall when ladders are added. Here every step is a trial instead:
  - a step (90 s at one rate) breaks when any of its three ingress readings is above the NFR (p95 > 0.35 s or errors
    > 1%), as in the first rule;
  - per pod count N, the chance that a step breaks rises with the load; one logistic curve per N is fitted to every
    step of every ladder of N (Firth's penalised likelihood, so a curve with no overlap between clean and broken steps
    still has a finite slope);
  - capacity C(N) = the load where half the steps break; safe load S(N) = the load where 5% break; p(N) = S(N) / C(N);
  - p = the smallest p(N): one share of capacity that is safe for every pod count;
  - precision: 95% interval from 2000 bootstrap resamples of whole ladders within each N (seed 44). p counts as
    reproducible when the half-width of its interval is <= 0.02, one step of the ladder. Otherwise the report gives the
    number of ladders of the binding N that would bring it there (half-width ~ 1 / sqrt(ladders)).
The expected value of these estimates does not depend on how many ladders were run; only their interval narrows.

  .venv/bin/python3 5-ml-training/data_study/latency_curve_p_rule.py             -> data_study/latency_curve_p_rule.md
  .venv/bin/python3 5-ml-training/data_study/latency_curve_p_rule.py --reps 1,2,3 -> latency_curve_p_rule.reps-1-2-3.md
"""
import argparse
import csv
import random
import statistics as st
from pathlib import Path

import numpy as np
from scipy.optimize import minimize

HERE = Path(__file__).resolve().parent
OUT = HERE / "latency_curve"
REPORT = HERE / "latency_curve_p_rule.md"
NFR_P95, NFR_ERR, READ_AT = 0.35, 0.01, (60, 75, 89)
RISK, HALF_WIDTH, BOOT, SEED = 0.05, 0.02, 2000, 44
# The v16 model (A37 candidate p025_d0.5, data_study/study.md): the top of each pod count's healthy band, rps.
V16_TOP = {1: 56.9, 2: 115.7, 3: 173.1, 4: 228.2, 5: 269.7}


def load(reps=None):
    steps = []
    for path in sorted(OUT.glob("run[0-9].csv")):
        for r in csv.DictReader(open(path)):
            if r["power"] != "AC" or (reps and int(r["rep"]) not in reps):
                continue
            s = {"rep": int(r["rep"]), "pods": int(r["pods"]), "rate": float(r["rate"]), "time": r["time"]}
            for t in READ_AT:
                s[t] = float(r[f"p95_{t}"]) if r[f"p95_{t}"] else None
                s[f"e{t}"] = float(r[f"err_{t}"] or 0)
            steps.append(s)
    lad = {}
    for s in steps:
        lad.setdefault((s["rep"], s["pods"]), []).append(s)
    return {k: sorted(v, key=lambda s: s["rate"]) for k, v in sorted(lad.items())}


def broke(s, nfr=NFR_P95, t=None):
    ts = READ_AT if t is None else (t,)
    return any(s[x] is None or s[x] > nfr or s[f"e{x}"] > NFR_ERR for x in ts)


def firth(x, y):
    """Logistic regression with Firth's penalty (Jeffreys prior): P(y=1) = 1 / (1 + exp(-(a + b x)))."""
    x, y = np.asarray(x, float), np.asarray(y, float)
    xm, xs = x.mean(), x.std()
    X = np.c_[np.ones_like(x), (x - xm) / xs]

    def neg(w):
        z = X @ w
        p = 1 / (1 + np.exp(-z))
        info = X.T @ (X * (p * (1 - p))[:, None])
        return -(np.sum(y * z - np.logaddexp(0, z)) + 0.5 * np.log(np.linalg.det(info)))

    w = minimize(neg, [0.0, 1.0], method="Nelder-Mead",
                 options={"xatol": 1e-9, "fatol": 1e-12, "maxiter": 20000}).x
    b = w[1] / xs
    return w[0] - b * xm, b


def at(ab, q):
    a, b = ab
    return (np.log(q / (1 - q)) - a) / b


def curves(lad, nfr=NFR_P95, risk=RISK):
    """Per pod count: (C(N), S(N), p(N)) from every step of its ladders."""
    out = {}
    for n in sorted({k[1] for k in lad}):
        ss = [s for k, v in lad.items() if k[1] == n for s in v]
        ab = firth([s["rate"] for s in ss], [broke(s, nfr) for s in ss])
        c, s_ = at(ab, 0.5), at(ab, risk)
        out[n] = (c, s_, s_ / c)
    return out


def bootstrap(lad):
    rng = random.Random(SEED)
    by_n = {}
    for k in lad:
        by_n.setdefault(k[1], []).append(k)
    draws = []
    for _ in range(BOOT):
        pick = {}
        for n, ks in by_n.items():
            for i in range(len(ks)):
                pick[(i, n)] = lad[rng.choice(ks)]     # a resample of whole ladders, within each pod count
        draws.append(curves(pick))
    return by_n, draws


def ci(v):
    return float(np.percentile(v, 2.5)), float(np.percentile(v, 97.5))


def interp(ss, rate, key=89):
    pts = [(s["rate"], s[key]) for s in ss if s[key] is not None]
    for (r0, v0), (r1, v1) in zip(pts, pts[1:]):
        if r0 <= rate <= r1:
            return v0 + (rate - r0) / (r1 - r0) * (v1 - v0)
    return None


def crossing(ss, level, key=89):
    prev = None
    for s in ss:
        v = s[key]
        if v is None:
            continue
        if v > level:
            return s["rate"] if prev is None or v <= prev[1] else prev[0] + (level - prev[1]) / (v - prev[1]) * (s["rate"] - prev[0])
        prev = (s["rate"], v)
    return None


def first_rule(lad):
    """A44's first rule on the same ladders: C'(N) = mean first step whose +89 reading breaks; p = the largest share
    (0.5% grid) with no broken step (any reading) at a rate <= p x C'(N) in any ladder."""
    cap = {}
    for n in sorted({k[1] for k in lad}):
        firsts = [next((s["rate"] for s in v if broke(s, t=89)), None) for k, v in lad.items() if k[1] == n]
        firsts = [x for x in firsts if x is not None]
        cap[n] = st.mean(firsts) if firsts else None
    best = None
    for i in range(161):
        q = 0.50 + 0.005 * i
        if any(broke(s) for k, v in lad.items() if cap.get(k[1]) for s in v if s["rate"] <= q * cap[k[1]]):
            break
        best = q
    return cap, best


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--reps", help="comma-separated repetitions to use (default: all)")
    a = ap.parse_args()
    reps = {int(x) for x in a.reps.split(",")} if a.reps else None
    report = HERE / f"latency_curve_p_rule.reps-{'-'.join(sorted(a.reps.split(',')))}.md" if a.reps else REPORT
    lad = load(reps)
    pods = sorted({k[1] for k in lad})
    est = curves(lad)
    by_n, draws = bootstrap(lad)
    pmin = min(e[2] for e in est.values())
    bind = min(est, key=lambda n: est[n][2])
    pmin_ci = ci([min(d[n][2] for n in d) for d in draws])
    hw = (pmin_ci[1] - pmin_ci[0]) / 2
    f3 = lambda x: "–" if x is None else f"{x:.3f}"

    out = ["# A44, second rule: a p that does not fall as ladders are added", "",
           f"Made by `latency_curve_p_rule.py`{' --reps ' + a.reps if a.reps else ''}. Ladders (repetition, pods): "
           f"{', '.join(f'{r}/{n}' for r, n in lad)}; AC steps only. A step breaks when any of its three ingress "
           f"readings is above the NFR. Risk = {RISK:.0%}; 95% intervals from {BOOT} bootstrap resamples of whole "
           f"ladders within each pod count (seed {SEED}).", "",
           "## 1. Per pod count", "",
           "| Pods | Ladders | Steps (broken) | C(N), 50% break | S(N), 5% break (95% interval) | p(N) (95% interval) | "
           "v16 band top | v16 top vs S(N) |", "|---|---|---|---|---|---|---|---|"]
    verdicts = {}
    for n in pods:
        c, s_, p = est[n]
        sci, pci = ci([d[n][1] for d in draws]), ci([d[n][2] for d in draws])
        ss = [s for k, v in lad.items() if k[1] == n for s in v]
        top = V16_TOP.get(n)
        v = "–" if top is None else ("safe (below the interval)" if top <= sci[0] else
                                     "unsafe (above the interval)" if top >= sci[1] else "undecided (inside)")
        verdicts[n] = v
        out.append(f"| {n} | {len(by_n[n])} | {len(ss)} ({sum(broke(x) for x in ss)}) | {c:.1f} | {s_:.1f} "
                   f"({sci[0]:.1f}–{sci[1]:.1f}) | {p:.3f} ({pci[0]:.3f}–{pci[1]:.3f}) | {top} "
                   f"({'–' if top is None else f'{top / c:.1%} of C'}) | {v} |")
    need = int(np.ceil(len(by_n[bind]) * (hw / HALF_WIDTH) ** 2))
    out += ["", "## 2. p and whether it reproduces", "",
            f"- **p = min over N of p(N) = {pmin:.3f}** (set by {bind} pod(s)), 95% interval "
            f"{pmin_ci[0]:.3f}–{pmin_ci[1]:.3f}, half-width {hw:.3f}.",
            f"- Reproducible (half-width <= {HALF_WIDTH}): **{'yes' if hw <= HALF_WIDTH else 'no'}**."
            + ("" if hw <= HALF_WIDTH else f" About {need} ladders of {bind} pod(s) would bring it there "
                                           f"(now {len(by_n[bind])})."), ""]

    lv_n = {}
    for n in pods:
        v = [interp(ss, est[n][1]) for k, ss in lad.items() if k[1] == n]
        lv_n[n] = [x for x in v if x is not None]
    lv_p = [interp(ss, pmin * est[k[1]][0]) for k, ss in lad.items()]
    lv_p = [x for x in lv_p if x is not None]
    today = [crossing(ss, 0.25) / est[k[1]][0] for k, ss in lad.items() if crossing(ss, 0.25)]
    out += ["## 3. The latency level these give (the number that is 0.25 s today)", "",
            "- p95 (+89) at S(N), median over the ladders of N: " +
            ", ".join(f"{n} pod(s) {st.median(lv_n[n]):.3f} s" for n in pods if lv_n[n]) + ".",
            f"- p95 (+89) at p × C(N), median over every ladder: "
            f"{st.median(lv_p):.3f} s ({min(lv_p):.3f}–{max(lv_p):.3f})." if lv_p else "- (no ladder reaches p × C)",
            f"- Today's 0.25 s sits at {st.median(today):.1%} of C(N) (median over ladders, "
            f"{min(today):.1%}–{max(today):.1%}).", ""]

    cap1, p1 = first_rule(lad)
    out += ["## 4. Checks (reported, they do not change p)", "",
            f"- A44's first rule on the same ladders: C'(N) = {' / '.join(f3(cap1[n]) for n in pods)} rps, "
            f"p = {f3(p1)}.", "- Leave one ladder out, binding pod count:"]
    for k in [k for k in lad if k[1] == bind]:
        rest = {j: v for j, v in lad.items() if j != k and j[1] == bind}
        out.append(f"  - without repetition {k[0]}: p({bind}) = {curves(rest)[bind][2]:.3f}")
    old = {k: v for k, v in lad.items() if k[0] <= 3}
    new = {k: v for k, v in lad.items() if k[0] >= 4}
    for name, part in (("repetitions 1–3 (10–11/12)", old), ("repetitions 4– (after the rule)", new)):
        part1 = {k: v for k, v in part.items() if k[1] == 1}
        if len(part1) >= 2 and len(part1) < len([k for k in lad if k[1] == 1]):
            e = curves(part1)[1]
            _, dr = bootstrap(part1)
            lo, hi = ci([d[1][2] for d in dr])
            out.append(f"- 1 pod, {name}, {len(part1)} ladders: p(1) = {e[2]:.3f} ({lo:.3f}–{hi:.3f}), "
                       f"C(1) = {e[0]:.1f}, S(1) = {e[1]:.1f} rps")
    out.append("- Each 1-pod ladder alone (C(1), S(1), p(1); start time): " + "; ".join(
        f"rep {k[0]} {curves({k: v})[1][0]:.1f} / {curves({k: v})[1][1]:.1f} / {curves({k: v})[1][2]:.3f} "
        f"({v[0]['time']})" for k, v in lad.items() if k[1] == 1))
    out.append("- Other risk levels, p(N) for N = " + "/".join(map(str, pods)) + ": " + "; ".join(
        f"{q:.1%}: " + " / ".join(f"{e[2]:.3f}" for e in curves(lad, risk=q).values()) for q in (0.01, 0.025, 0.10)))
    out.append("- Other NFRs, same rule, p(N) and p: " + "; ".join(
        f"{nfr} s: " + " / ".join(f"{e[2]:.3f}" for e in curves(lad, nfr=nfr).values())
        + f" → {min(e[2] for e in curves(lad, nfr=nfr).values()):.3f}" for nfr in (0.30, 0.40, 0.50)))
    out.append("")
    report.write_text("\n".join(out))
    print("\n".join(out))


if __name__ == "__main__":
    main()
