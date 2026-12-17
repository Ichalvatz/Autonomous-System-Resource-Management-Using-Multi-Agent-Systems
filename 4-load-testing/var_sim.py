"""
Topics 9 + 11 (2026-12-17): the offline test of the ± in the normal load (k6/baseline8_var.py), declared in
thesis_notes/after_meeting_2026-12-07.md («Το offline τεστ του ±») before any result.

What it simulates: svm-hpa's pod count with the 1-8 model (data_study/candidates/p025_8pods), with the detector's own
functions (variants.capacity_target, load_trend), every 10 s:
  - the reading's load = the k6 arrival rate averaged over the window (1 m; after a pod-count change, once the new
    pods are ready, 1 m for MIN_CLEAN_SECONDS, then data since then only, as nfr_metrics.clean_window) + N(0, 0.5) rps;
  - a capacity request at the first reading outside the band (AIOPS_CAPACITY_STREAK 1), none while one is pending;
  - the HPA shows the new count 10 s (25%) or 20 s (75%) after the request (the live 1-8 runs: 10-20 s); new pods
    ready 9-32 s after the request (A44 measured), not before the count shows; a scale-down is ready at once.
Not simulated: latency (so no wake-up of the agent, and no in-band anomaly), the agent, a slow machine.

  V   (validation) baseline8.js as frozen, 20 phases of the 10 s grid, against the two live svm-hpa runs of 13/12.
  L0  baseline8.js (no ±), 200 seeds (phase and measurement noise only).
  L1  plateaus ±10%, ramps 2-4 min, noise ±2.5% / 30 s (the proposal), 200 seeds.
  L2  as L1 with noise ±5% (the stress variant), 200 seeds.

  .venv/bin/python3 4-load-testing/var_sim.py   -> 4-load-testing/var_sim.md, var_sim.json
"""
import json
import os
import random
import re
import sys
from collections import deque
from datetime import datetime, time as dtime
from functools import lru_cache

import numpy as np

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
os.environ["AIOPS_MAX_PODS"] = "8"
os.environ["AIOPS_CAPACITY_TABLE"] = os.path.join(ROOT, "5-ml-training", "capacity_table_8pods.json")
sys.path.insert(0, os.path.join(ROOT, "3-ai-agent"))
sys.path.insert(0, os.path.join(ROOT, "4-load-testing", "k6"))
import health_model   # noqa: E402
import nfr_metrics    # noqa: E402
import variants       # noqa: E402
from anomaly_detector import load_trend   # noqa: E402
import baseline8_var  # noqa: E402

MODEL = os.path.join(ROOT, "5-ml-training", "data_study", "candidates", "p025_8pods", "health_model.pkl")
TABLE = {int(k): v["max_safe_rps"] for k, v in json.load(open(nfr_metrics.CAPACITY_TABLE)).items()
         if int(k) <= 8 and v.get("max_safe_rps")}
LIVE = ["eval_baseline8_svmhpa_20261213_1357", "eval_baseline8_svmhpa_20261213_1549"]
SEEDS = range(1, 201)
LEVELS = {"L0": (0.0, 0.0, (3, 3)), "L1": (0.10, 0.025, (2, 4)), "L2": (0.10, 0.05, (2, 4))}
INTERVAL, WINDOW, MIN_CLEAN = 10, 60, nfr_metrics.MIN_CLEAN_SECONDS
BUNDLE = health_model.load(MODEL, window_noise=False)
MAX_APART_S = 600       # back-and-forth: opposite changes at most this far apart ...
# ... while the noise-free profile did not move the second change's way between them (from 60 s before the first)


@lru_cache(maxsize=None)
def _target(rps_c, reps, trend_c):
    t = variants.capacity_target(BUNDLE, {"throughput": rps_c / 100, "replicas": reps},
                                 None if trend_c is None else trend_c / 100)
    return t


def needed(rps):
    for n in sorted(TABLE):
        if rps <= TABLE[n]:
            return n
    return max(TABLE)


def arrival(stages):
    """k6's ramping-arrival-rate at 1 s resolution (straight lines between stage targets, from 0)."""
    pts_t, pts_r, t = [0], [0.0], 0
    for sec, rps in stages:
        t += sec
        pts_t.append(t)
        pts_r.append(rps)
    grid = np.arange(0, t + 1)
    return np.interp(grid, pts_t, pts_r)


def simulate(stages, corners, rng):
    r = arrival(stages)
    cum = np.concatenate([[0.0], np.cumsum(r)])     # cum[t] = sum of r[0..t-1]
    end = len(r) - 1
    base = np.interp(np.arange(0, end + 1), [c[0] for c in corners], [c[1] for c in corners])
    spec = ready = 1
    pending = None             # {"target", "at", "show_at", "ready_at"}
    ready_at, window_from, following = None, None, False
    history = deque()
    changes, requests = [], []
    under = over = correct = under_true = 0
    replica_s = 0.0
    t = rng.uniform(0, INTERVAL)
    while t <= end:
        ti = int(t)
        # the HPA and the pods
        if pending is not None and spec != pending["target"] and t >= pending["show_at"]:
            old, spec = spec, pending["target"]
            changes.append((t, old, spec))
            ready_at = max(t, pending["ready_at"]) if spec > old else t
            if spec < old:
                ready = spec
            following, window_from = True, None
        if following and ready_at is not None and t >= ready_at:
            ready = spec
            if window_from is None:
                window_from = t        # the reading that shows the pods ready starts the post-change data
            following = False
        w = WINDOW
        if window_from is not None:
            age = t - window_from
            if age >= WINDOW:
                window_from = None
            elif age >= MIN_CLEAN:
                w = age
        lo = max(0, ti - int(w))
        rps = (cum[ti] - cum[lo]) / max(1, ti - lo) + rng.gauss(0, 0.5)
        if pending is not None and spec == pending["target"]:
            pending = None
        elif pending is not None and t - pending["at"] >= health_model.ROLLOUT_WAIT_SECONDS:
            pending = None
        history.append((t, rps))
        while history and t - history[0][0] > 60:
            history.popleft()
        trend = load_trend(history)
        if rps >= 1.0:
            target = _target(round(rps * 100), spec, None if trend is None else round(trend * 100))
            if target is not None and pending is None and target != spec:
                requests.append((t, spec, target))
                d = rng.uniform(9, 32)
                pending = {"target": target, "at": t, "show_at": t + (10 if rng.random() < 0.25 else 20),
                           "ready_at": t + d}
            # evaluate_run's provisioning (the 1 m load against the table) and the true-load under-provisioning
            n = needed((cum[ti] - cum[max(0, ti - 60)]) / max(1, ti - max(0, ti - 60)))
            under += INTERVAL * (spec < n)
            over += INTERVAL * (spec > n)
            correct += INTERVAL * (spec == n)
            under_true += INTERVAL * (ready < needed(r[ti]))
        replica_s += INTERVAL * spec
        t += INTERVAL
    flaps = 0
    for (t1, a1, b1), (t2, a2, b2) in zip(changes, changes[1:]):
        if (b1 - a1) * (b2 - a2) < 0 and t2 - t1 <= MAX_APART_S:
            seg = base[max(0, int(t1) - 60):int(t2) + 1]
            moved_down = (np.diff(seg) < -1e-9).any()
            moved_up = (np.diff(seg) > 1e-9).any()
            if (b2 < a2 and not moved_down) or (b2 > a2 and not moved_up):
                flaps += 1
    judged = under + over + correct
    return {"changes": changes, "request_list": requests, "requests": len(requests), "flaps": flaps, "peak": max([1] + [b for _, _, b in changes]),
            "correct_pct": 100 * correct / judged, "under_s": under, "over_s": over, "under_true_s": under_true,
            "replica_min": replica_s / 60}


def live_requests(folder):
    path = os.path.join(ROOT, "4-load-testing", folder)
    t0 = datetime.strptime(open(os.path.join(path, "window.txt")).read().split("\n")[0].strip(), "%Y-%m-%d %H:%M:%S")
    out = []
    for line in open(os.path.join(path, "controller.log")):
        m = re.match(r"\[(\d\d:\d\d:\d\d)\] Capacity: [\d.]+ rps .* (\d+) -> (\d+) requested", line)
        if m:
            t = datetime.combine(t0.date(), dtime.fromisoformat(m.group(1)))
            out.append(((t - t0).total_seconds(), int(m.group(2)), int(m.group(3))))
    return out


def validate():
    base, corners = baseline8_var.profile(0, 0.0, 0.0, (3, 3))
    lives = {f: live_requests(f) for f in LIVE}
    rows, ok_all = [], True
    for f, live in lives.items():
        matched = []
        for phase in range(20):
            res = simulate(base, corners, random.Random(1000 + phase))
            sim = res["request_list"]
            m = 0
            for tl, a, b in live:
                if any(a == sa and b == sb and abs(tl - ts) <= 20 for ts, sa, sb in sim):
                    m += 1
            matched.append(m)
        share = min(matched) / len(live)
        ok = share >= 0.8
        ok_all &= ok
        rows.append((f, len(live), min(matched), max(matched), share, ok))
    ref = simulate(base, corners, random.Random(1000))
    return rows, ok_all, ref, lives


def run_levels():
    out = {}
    for name, (p, a, ramp) in LEVELS.items():
        runs = []
        for s in SEEDS:
            stages, corners = (baseline8_var.profile(0, 0.0, 0.0, (3, 3)) if name == "L0"
                               else baseline8_var.profile(s, p, a, ramp))
            res = simulate(stages, corners, random.Random(s))
            res.pop("changes")
            res.pop("request_list")
            runs.append(res)
        out[name] = runs
    return out


def summary(runs):
    def med(k):
        return float(np.median([r[k] for r in runs]))
    peaks = {n: sum(r["peak"] == n for r in runs) for n in range(5, 9)}
    return {"n": len(runs), "peak": peaks, "requests_med": med("requests"),
            "flap_runs": sum(r["flaps"] > 0 for r in runs), "flaps_total": sum(r["flaps"] for r in runs),
            "correct_med": med("correct_pct"), "under_med": med("under_s"), "over_med": med("over_s"),
            "under_true_med": med("under_true_s"), "under_true_p90": float(np.percentile([r["under_true_s"] for r in runs], 90)),
            "replica_min_med": med("replica_min")}


def main():
    rows, ok, ref, lives = validate()
    lines = ["# The offline test of the ± (topics 9 + 11, 17/12)", "",
             "Made by `var_sim.py`; the rule is in `thesis_notes/after_meeting_2026-12-07.md` («Το offline τεστ του ±»), "
             "declared before any result. Latency, the agent and the machine are not simulated: this is the SVM's pod "
             "count only.", "", "## V. Validation against the two live svm-hpa runs of 13/12", "",
             "| Live run | Requests | Matched (worst / best of 20 phases) | Share (worst) | ≥ 80% |", "|---|---|---|---|---|"]
    for f, n, lo, hi, share, k in rows:
        lines.append(f"| {f} | {n} | {lo} / {hi} | {share:.0%} | {'✓' if k else '✗'} |")
    lines += ["", "Simulated requests (phase 0): " + ", ".join(f"{t:.0f}s {a}→{b}" for t, a, b in ref["request_list"]),
              "", "Live requests: " + "; ".join(f"{f[-13:]}: " + ", ".join(f"{t:.0f}s {a}→{b}" for t, a, b in L)
                                                for f, L in lives.items()), ""]
    result = {"validation": [list(r) for r in rows], "validation_pass": ok}
    if not ok:
        lines.append("**V fails: the simulation is not used for the levels (the rule); go to the live check.**")
    else:
        levels = run_levels()
        sums = {k: summary(v) for k, v in levels.items()}
        result["levels"] = sums
        lines += ["## The levels (200 seeds each)", "",
                  "| Level | Peak 8 / 7 / 6 / 5 | Requests (median) | Runs with back-and-forth | Back-and-forth (all) | "
                  "Correct prov. % (median) | Under by the table, s (median) | Under by the true load, s (median / p90) | "
                  "Replica-min (median) |", "|---|---|---|---|---|---|---|---|---|"]
        for k, s in sums.items():
            pk = s["peak"]
            lines.append(f"| {k} | {pk[8]} / {pk[7]} / {pk[6]} / {pk[5]} | {s['requests_med']:.0f} | "
                         f"{s['flap_runs']} ({100 * s['flap_runs'] / s['n']:.1f}%) | {s['flaps_total']} | "
                         f"{s['correct_med']:.1f} | {s['under_med']:.0f} | {s['under_true_med']:.0f} / "
                         f"{s['under_true_p90']:.0f} | {s['replica_min_med']:.1f} |")
        l0, l1 = sums["L0"], sums["L1"]
        flap_ok = l1["flap_runs"] <= 0.05 * l1["n"]
        under_ok = l1["under_true_med"] <= l0["under_true_med"] + 30
        lines += ["", "## The rule for L1", "",
                  f"- back-and-forth in ≤ 5% of runs: {l1['flap_runs']}/{l1['n']} → {'✓' if flap_ok else '✗'}",
                  f"- median under-provisioning by the true load ≤ L0 + 30 s: {l1['under_true_med']:.0f} vs "
                  f"{l0['under_true_med']:.0f} + 30 → {'✓' if under_ok else '✗'}",
                  f"- **L1 {'goes to the live check' if flap_ok and under_ok else 'fails: a smaller level, same rule'}**"]
        result["L1_pass"] = bool(flap_ok and under_ok)
    open(os.path.join(ROOT, "4-load-testing", "var_sim.md"), "w").write("\n".join(lines) + "\n")
    json.dump(result, open(os.path.join(ROOT, "4-load-testing", "var_sim.json"), "w"), indent=1)
    print("\n".join(lines))


if __name__ == "__main__":
    main()
