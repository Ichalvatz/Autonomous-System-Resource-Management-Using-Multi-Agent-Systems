# The offline test of the ± (topics 9 + 11, 17/12)

Made by `var_sim.py`; the rule is in `thesis_notes/after_meeting_2026-12-07.md` («Το offline τεστ του ±»), declared before any result. Latency, the agent and the machine are not simulated: this is the SVM's pod count only.

## V. Validation against the two live svm-hpa runs of 13/12

| Live run | Requests | Matched (worst / best of 20 phases) | Share (worst) | ≥ 80% |
|---|---|---|---|---|
| eval_baseline8_svmhpa_20261213_1357 | 12 | 10 / 11 | 83% | ✓ |
| eval_baseline8_svmhpa_20261213_1549 | 14 | 12 / 14 | 86% | ✓ |

Simulated requests (phase 0): 428s 1→2, 788s 2→3, 1148s 3→4, 1518s 4→5, 1858s 5→6, 2238s 6→7, 2548s 7→8, 2948s 8→7, 3048s 7→6, 3308s 6→5, 3398s 5→4, 3668s 4→3, 3758s 3→2, 4098s 2→1

Live requests: 20261213_1357: 426s 1→2, 787s 2→3, 1149s 3→4, 1520s 4→5, 1862s 5→6, 2243s 6→8, 2958s 8→6, 3310s 6→5, 3400s 5→4, 3671s 4→3, 3761s 3→2, 4093s 2→1; 20261213_1549: 425s 1→2, 786s 2→3, 1148s 3→4, 1519s 4→5, 1860s 5→6, 2232s 6→7, 2553s 7→8, 2955s 8→7, 3046s 7→6, 3307s 6→5, 3397s 5→4, 3658s 4→3, 3758s 3→2, 4090s 2→1

## The levels (200 seeds each)

| Level | Peak 8 / 7 / 6 / 5 | Requests (median) | Runs with back-and-forth | Back-and-forth (all) | Correct prov. % (median) | Under by the table, s (median) | Under by the true load, s (median / p90) | Replica-min (median) |
|---|---|---|---|---|---|---|---|---|
| L0 | 200 / 0 / 0 / 0 | 14 | 0 (0.0%) | 0 | 82.1 | 60 | 260 / 280 | 300.5 |
| L1 | 183 / 17 / 0 / 0 | 13 | 36 (18.0%) | 37 | 71.4 | 60 | 260 / 300 | 305.0 |
| L2 | 191 / 9 / 0 / 0 | 14 | 87 (43.5%) | 108 | 70.5 | 60 | 270 / 320 | 305.2 |

## The rule for L1

- back-and-forth in ≤ 5% of runs: 36/200 → ✗
- median under-provisioning by the true load ≤ L0 + 30 s: 260 vs 260 + 30 → ✓
- **L1 fails: a smaller level, same rule**

## After the rule: the fallback and diagnostics (`var_sim_diag.py`, 200 seeds each)

| Case | Runs with back-and-forth | Back-and-forth (all) | Extra pod-min per back-and-forth | Peak 8 | Under by the true load, s (median) | Replica-min (median) |
|---|---|---|---|---|---|---|
| L1s (rule's fallback) | 25 (12.5%) | 25 | 1.1 | 179 | 260 | 304.8 |
| D1 plateaus ±10% only (ramps 3 min, no noise) | 9 (4.5%) | 9 | 0.6 | 175 | 260 | 304.3 |
| D2 ramps 2-4 min only | 0 (0.0%) | 0 | 0.0 | 200 | 260 | 301.4 |
| D3 noise ±2.5% only | 7 (3.5%) | 7 | 0.4 | 200 | 260 | 304.7 |
| D4 plateaus ±10% + ramps 2-4 min, no noise | 23 (11.5%) | 23 | 0.9 | 181 | 260 | 305.4 |
| D5 L1 with the trend look-ahead off | 0 (0.0%) | 0 | 0.0 | 167 | 270 | 303.6 |
| D6 L1 with ramps 3-4 min | 21 (10.5%) | 23 | 0.9 | 181 | 260 | 329.8 |
