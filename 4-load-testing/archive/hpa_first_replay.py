#!/usr/bin/env python3
"""
A38, 4.1: "HPA first, the agent after", replayed on the recorded HPA runs of v15 (the round of 23/11 and the valid runs
of the campaign of 26-27/11).

The variant: the HPA scales; the detector (same SVM, same streak, cooldown and follow of a pod-count change as
replay_model.detector) wakes the agent only for an anomaly that capacity does not explain: the model's minimum pod count
(for the load and the trend, as in the agent's facts) <= the current pods, and the latency or the errors above the safe
level. Over- and under-provisioning are the HPA's job.

Per HPA run: the wake-ups the variant would have (normal load: LLM calls with no capacity reason; faults: how long after
the fault), against the agent-first detector on the same series and the wake-ups of the recorded agent runs.

  .venv/bin/python3 4-load-testing/archive/hpa_first_replay.py   -> archive/hpa_first_replay.md
"""
import os
import sys
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import replay_model as rm  # noqa: E402
from replay_model import ad, hm, nfr_metrics  # noqa: E402

OUT = HERE / "hpa_first_replay.md"
TAGS = ["campaign-v15-2026-11-23", "campaign-v15-2026-11-26"]


def capacity_explains(bundle, r, trend):
    rps = r["throughput"]
    need, _ = hm.min_healthy_pods(bundle, max(rps, rps + max(0.0, trend or 0.0) * 1.5))
    bad = r["latency_p95"] > nfr_metrics.SAFE_P95 or (r["error_rate"] or 0) > nfr_metrics.SAFE_ERRORS
    return not (need <= int(round(r["replicas"])) and bad)


def detector(points, after_hpa, bundle=None):
    """replay_model.detector with the variant's filter at the wake-up: a filtered anomaly neither wakes the agent nor
    starts the cooldown; the streak goes on, so it wakes as soon as the condition holds."""
    bundle = bundle or rm.BUNDLE
    wakes, streak, start, last_reps, follow, cooldown_until = [], 0, None, None, None, -1e18
    for t, r in points:
        if r is None:
            streak = 0
            continue
        if last_reps is not None and r["replicas"] != last_reps:
            follow = {"seen": t, "start": None, "points": []}
        last_reps = r["replicas"]
        if follow is not None and follow["start"] is None:
            if (r["ready_replicas"] or 0) >= r["replicas"] or t - follow["seen"] >= hm.ROLLOUT_WAIT_SECONDS:
                follow["start"] = t
            streak = 0
            continue
        if follow is not None and t - follow["start"] < nfr_metrics.WINDOW_SECONDS:
            r = rm.clean_reading(follow["start"], t)
            if r is None:
                streak = 0
                continue
        if r["throughput"] < ad.MIN_THROUGHPUT_RPS:
            streak = 0
            continue
        s = hm.score(bundle, r)
        verdict = None
        if follow is not None and follow["start"] is not None:
            follow["points"].append((t - follow["start"], s))
            verdict = hm.judge_trajectory(bundle, follow["points"])
            follow = follow if verdict == "WAIT" else None
        if verdict == "WAIT":
            streak = 0
            continue
        if s < 0:
            streak += 1
            start = t if streak == 1 else start
        else:
            streak = 0
        if verdict is not None and verdict.startswith("UNSTABLE"):
            streak = max(streak, ad.ANOMALY_STREAK_REQUIRED)
        if streak >= ad.ANOMALY_STREAK_REQUIRED and t >= cooldown_until:
            if after_hpa and capacity_explains(bundle, r, rm.trend_at(points, t)):
                continue
            wakes.append((t, start, r))
            streak = 0
            cooldown_until = t + ad.AGENT_COOLDOWN_SECONDS
    return wakes


def main():
    lines = ["# HPA first, the agent after: replayed on the HPA runs of v15 (A38, 4.1)", "",
             "The detector of v15 on each HPA run's series (`replay_model.detector`: streak 3, cooldown 60 s, a pod-count "
             "change followed with the verification's rule). **Agent first** = every wake-up (what the agent of v15 would "
             "get); **after the HPA** = only anomalies capacity does not explain (minimum ≤ current pods and latency or "
             "errors above the safe level).", "",
             "| Run | Scenario | Agent first: wake-ups | After the HPA: wake-ups | After the HPA: first wake-up after the fault | "
             "What the HPA did |", "|---|---|---|---|---|---|"]
    totals = {}
    for tag in TAGS:
        for scenario, label, run_dir in rm.valid_runs(tag):
            if label != "hpa":
                continue
            start, end, fault, day = rm.run_info(run_dir)
            pts = [(t, r) for t, r in rm.series_points(run_dir) if start <= t <= end]
            first, hybrid = detector(pts, False), detector(pts, True)
            reps = [int(round(r["replicas"])) for _, r in pts if r]
            path = "→".join(str(x) for i, x in enumerate(reps) if i == 0 or x != reps[i - 1])
            after = [t - fault for t, _, _ in hybrid if fault and t >= fault]
            desc = "; ".join(f"{datetime.fromtimestamp(t):%H:%M:%S} {int(r['replicas'])}p {r['throughput']:.0f} rps "
                             f"p95 {r['latency_p95']:.2f} err {100 * (r['error_rate'] or 0):.1f}%" for t, _, r in hybrid)
            lines.append(f"| {os.path.basename(run_dir)} | {scenario} | {len(first)} | {len(hybrid)}"
                         f"{': ' + desc if desc else ''} | {f'{after[0]:.0f} s' if after else '-'} | {path} |")
            tot = totals.setdefault(scenario, [0, 0, 0, []])
            tot[0] += 1
            tot[1] += len(first)
            tot[2] += len(hybrid)
            tot[3] += after[:1]
    rm.save_clean_cache()
    lines += ["", "## Totals", "", "| Scenario | HPA runs | Agent first: wake-ups | After the HPA: wake-ups | "
              "After the HPA: first wake-up after the fault |", "|---|---|---|---|---|"]
    for scenario, (n, a, b, after) in totals.items():
        lines.append(f"| {scenario} | {n} | {a} | {b} | {', '.join(f'{x:.0f} s' for x in after) or '-'} |")
    OUT.write_text("\n".join(lines) + "\n")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
