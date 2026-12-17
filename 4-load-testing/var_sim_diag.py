"""
Topics 9 + 11 (2026-12-17), AFTER var_sim.py's result (L1 failed the declared rule: back-and-forth in 36/200 runs):
  L1s  the rule's own fallback: L1 with noise ±1.5% (same rule);
  D*   diagnostics, not part of the rule: one ingredient at a time, and L1 with the trend look-ahead off.
Each back-and-forth is also classified: "overshoot" = up by the look-ahead, then down while the noise-free load stays.

  .venv/bin/python3 4-load-testing/var_sim_diag.py   -> appends to 4-load-testing/var_sim.md
"""
import os
import random

import numpy as np

import var_sim as vs

CASES = [
    ("L1s (rule's fallback)", 0.10, 0.015, (2, 4), True),
    ("D1 plateaus ±10% only (ramps 3 min, no noise)", 0.10, 0.0, (3, 3), True),
    ("D2 ramps 2-4 min only", 0.0, 0.0, (2, 4), True),
    ("D3 noise ±2.5% only", 0.0, 0.025, (3, 3), True),
    ("D4 plateaus ±10% + ramps 2-4 min, no noise", 0.10, 0.0, (2, 4), True),
    ("D5 L1 with the trend look-ahead off", 0.10, 0.025, (2, 4), False),
    ("D6 L1 with ramps 3-4 min", 0.10, 0.025, (3, 4), True),
]


def run(p, a, ramp, lookahead):
    orig = vs._target
    if not lookahead:
        vs._target = lambda rps_c, reps, trend_c: orig(rps_c, reps, None)
    try:
        flap_runs = flaps = extra = 0
        peaks, unders, reps = [], [], []
        for s in vs.SEEDS:
            stages, corners = vs.baseline8_var.profile(s, p, a, ramp)
            res = vs.simulate(stages, corners, random.Random(s))
            base = np.interp(np.arange(0, int(corners[-1][0]) + 1), [c[0] for c in corners], [c[1] for c in corners])
            n = 0
            ch = res["changes"]
            for (t1, a1, b1), (t2, a2, b2) in zip(ch, ch[1:]):
                if (b1 - a1) * (b2 - a2) < 0 and t2 - t1 <= vs.MAX_APART_S:
                    seg = base[max(0, int(t1) - 60):int(t2) + 1]
                    md, mu = (np.diff(seg) < -1e-9).any(), (np.diff(seg) > 1e-9).any()
                    if (b2 < a2 and not md) or (b2 > a2 and not mu):
                        n += 1
                        extra += (t2 - t1) * abs(b2 - a2)
            flaps += n
            flap_runs += n > 0
            peaks.append(res["peak"])
            unders.append(res["under_true_s"])
            reps.append(res["replica_min"])
        return {"flap_runs": flap_runs, "flaps": flaps, "extra_pod_min": extra / 60 / max(1, flaps),
                "peak8": sum(x == 8 for x in peaks), "under_true_med": float(np.median(unders)),
                "replica_min_med": float(np.median(reps))}
    finally:
        vs._target = orig


def main():
    lines = ["", "## After the rule: the fallback and diagnostics (`var_sim_diag.py`, 200 seeds each)", "",
             "| Case | Runs with back-and-forth | Back-and-forth (all) | Extra pod-min per back-and-forth | Peak 8 | "
             "Under by the true load, s (median) | Replica-min (median) |", "|---|---|---|---|---|---|---|"]
    out = {}
    for name, p, a, ramp, la in CASES:
        r = run(p, a, ramp, la)
        out[name] = r
        lines.append(f"| {name} | {r['flap_runs']} ({r['flap_runs'] / 2:.1f}%) | {r['flaps']} | {r['extra_pod_min']:.1f} | "
                     f"{r['peak8']} | {r['under_true_med']:.0f} | {r['replica_min_med']:.1f} |")
    text = "\n".join(lines) + "\n"
    with open(os.path.join(vs.ROOT, "4-load-testing", "var_sim.md"), "a") as f:
        f.write(text)
    print(text)


if __name__ == "__main__":
    main()
