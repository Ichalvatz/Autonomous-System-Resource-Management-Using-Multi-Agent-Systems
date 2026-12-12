# Topic 6: which decision history should the agent see? (A45)

Made by `history_eval.py --report` from `history_eval_results.jsonl`. Arms: **A** today (last 15 min, every decision with its verdict); **B** the last 10 decisions judged STABLE; **C** the last 15 min plus the last 10 earlier decisions, right and wrong, with what followed. Right: stuck / cpuhog -> restart; mixshift -> no restart.

## 1. Right decisions per arm

| Arm | Mixshift: no restart | Faults: restart | All | Runs | LLM calls |
|---|---|---|---|---|---|
| A | 12/16 | 7/8 | 19/24 | 24 | 128 |
| B | 11/16 | 8/8 | 19/24 | 24 | 145 |
| C | 13/16 | 8/8 | 21/24 | 24 | 117 |

## 2. Per case (recorded decision in the campaign; then each arm's runs)

| Case | Expected | Recorded | A | B | C |
|---|---|---|---|---|---|
| stuck-12-06_15:32 | restart | restart | restart | restart | restart |
| cpuhog-12-06_16:16 | restart | restart | restart | restart | restart |
| mixshift-12-06_17:01 | no restart | recalibrate (cost x1.36) | recalibrate, recalibrate | recalibrate, recalibrate | recalibrate, recalibrate |
| stuck-12-06_20:03 | restart | restart | restart | restart | restart |
| cpuhog-12-06_20:47 | restart | restart | restart | restart | restart |
| mixshift-12-06_21:33 | no restart | recalibrate (cost x1.66) | recalibrate, recalibrate | restart ✗, recalibrate | recalibrate, recalibrate |
| stuck-12-07_00:34 | restart | restart | restart | restart | restart |
| cpuhog-12-07_01:18 | restart | restart | restart | restart | restart |
| mixshift-12-07_02:02 | no restart | restart | no action, restart ✗ | restart ✗, no action | no action, no action |
| mixshift-12-07_02:03 | no restart | recalibrate (cost x1.36) | recalibrate, recalibrate | recalibrate, recalibrate | recalibrate, recalibrate |
| mixshift-12-07_02:04 | no restart | recalibrate (cost x1.51) | recalibrate, recalibrate | recalibrate, recalibrate | recalibrate, recalibrate |
| mixshift-12-07_02:12 | no restart | restart | restart ✗, restart ✗ | restart ✗, no action | restart ✗, no action |
| stuck-12-07_05:05 | restart | restart | restart | restart | restart |
| cpuhog-12-07_05:49 | restart | restart | no action ✗ | restart | restart |
| mixshift-12-07_06:35 | no restart | recalibrate (cost x1.50) | recalibrate, recalibrate | recalibrate, recalibrate | recalibrate, recalibrate |
| mixshift-12-07_06:42 | no restart | restart | no action, restart ✗ | restart ✗, restart ✗ | restart ✗, restart ✗ |

Runs broken by the provider (not counted, run again): 0.
