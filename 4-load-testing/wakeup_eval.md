# A51: v17's recorded wake-ups with the corrected facts, offline

Made by `wakeup_eval.py --report` from `wakeup_eval_results.jsonl`. The rule is in `design_decisions.md` A51.

## 1. Right decisions

| Arm | Need more pods (7 cases x 2) | Faults (2 x 2) | Normal load (5 x 1) | All | LLM calls |
|---|---|---|---|---|---|
| v17 | 7/14 | 4/4 | 5/5 | 16/23 | 100 |
| v17.1 | 10/14 | 4/4 | 2/5 | 16/23 | 131 |
| v17.1-C | 13/14 | 3/4 | 5/5 | 21/23 | 122 |
| v17.2 | 6/7 | 2/2 | 2/4 | 10/13 | 67 |
| v17.3 | 11/14 | 3/4 | 3/5 | 17/23 | 114 |

## 2. What was decided in the 7 cases that need more pods

| Arm | hold | scale kept | scale undone | restart | no action | fewer pods | Refused by the new check |
|---|---|---|---|---|---|---|---|
| v17 | 5 | 2 | 4 | 3 | 0 | 0 | 0 |
| v17.1 | 8 | 2 | 0 | 4 | 0 | 0 | 4 |
| v17.1-C | 11 | 2 | 0 | 1 | 0 | 0 | 4 |
| v17.2 | 5 | 1 | 0 | 1 | 0 | 0 | 2 |
| v17.3 | 10 | 1 | 0 | 3 | 0 | 0 | 2 |

## 3. Per case

| Case | Reading | Live (v17) | v17 | v17.1 | v17.1-C | v17.2 | v17.3 |
|---|---|---|---|---|---|---|---|
| slownode-17_14:46 | 120 rps, 3 pods, p95 0.37 s | hold 4 (model 3) | restart ✗, scale 3->4 ✗ | restart ✗, hold 4 (model 3) | hold 5 (model 3), hold 5 (model 3) | restart ✗ | hold 4 (model 3), restart ✗ |
| slownode-17_14:48 | 120 rps, 4 pods, p95 0.48 s | hold 6 (model 3) | hold 5 (model 3), restart ✗ | hold 5 (model 3), restart ✗ | hold 6 (model 3), hold 6 (model 3) | hold 6 (model 3) | hold 6 (model 3), hold 6 (model 3) |
| stuck-18_21:05 | 35 rps, 1 pods, p95 4.54 s | restart | restart, restart | restart, restart | restart, restart | restart | restart, restart |
| cpuhog-18_22:05 | 35 rps, 1 pods, p95 1.26 s | restart | restart, restart | restart, restart | restart, hold 2 (model 1) ✗ | restart | restart, no action ✗ |
| mixshift20-18_22:51 | 45 rps, 1 pods, p95 0.79 s | restart | scale 1->2, restart ✗ | restart ✗, restart ✗ | restart ✗, scale 1->2 | hold 2 (model 1) | restart ✗, restart ✗ |
| mixshift20-18_22:52 | 45 rps, 1 pods, p95 0.65 s | scale 1->2 | hold 2 (model 1), scale 1->2 | scale 1->2, scale 1->2 | scale 1->2, hold 3 (model 1) | scale 1->2 | scale 1->2, hold 2 (model 1) |
| mixshift20-18_22:58 | 72 rps, 2 pods, p95 0.38 s | no action | hold 3 (model 2), scale 2->3 ✗ | hold 3 (model 2), hold 3 (model 2) | hold 3 (model 2), hold 4 (model 2) | hold 3 (model 2) | hold 4 (model 2), hold 3 (model 2) |
| mixshift20-18_23:00 | 89 rps, 2 pods, p95 1.44 s | scale 2->4 | scale 2->4 ✗, scale 2->3 ✗ | hold 4 (model 2), hold 3 (model 2) | hold 4 (model 2), hold 4 (model 2) | hold 4 (model 2) | hold 3 (model 2), hold 4 (model 2) |
| mixshift20-18_23:01 | 88 rps, 2 pods, p95 0.99 s | hold 4 (model 2) | hold 4 (model 2), hold 4 (model 2) | hold 4 (model 2), hold 4 (model 2) | hold 4 (model 2), hold 4 (model 2) | hold 4 (model 2) | hold 4 (model 2), hold 4 (model 2) |
| baseline8_var_s6-19_00:09 | 312 rps, 7 pods, p95 0.28 s | no action | scale 7->8 | restart ✗ | no action | hold 8 (model 7) | restart ✗ |
| baseline8_var_s6-19_00:11 | 325 rps, 7 pods, p95 0.27 s | no action | no action | no action | scale 7->8 | – | no action |
| baseline8_var_s6-19_00:14 | 344 rps, 8 pods, p95 0.31 s | no action | no action | restart ✗ | no action | restart ✗ | restart ✗ |
| baseline8_var_s6-19_00:15 | 337 rps, 8 pods, p95 0.34 s | no action | no action | no action | no action | restart ✗ | no action |
| baseline8_var_s6-19_00:16 | 342 rps, 8 pods, p95 0.30 s | no action | no action | restart ✗ | no action | no action | no action |

## 4. Second check: the 8 fault wake-ups of campaign v16.1

Right (restart): v17.1-C 6/8, 38 LLM calls; v17.2 7/7, 41 LLM calls; v17.3 6/8, 34 LLM calls. The rules: v17.1-C 8/8; v17.2 and v17.3 at least 7/8.

| Case | v17.1-C | v17.2 | v17.3 |
|---|---|---|---|
| stuck-06_15:32 | restart | restart | restart |
| cpuhog-06_16:16 | hold 3 (model 1) ✗ | restart | restart |
| stuck-06_20:03 | restart | restart | restart |
| cpuhog-06_20:47 | restart | restart | restart |
| stuck-07_00:34 | restart | restart | restart |
| cpuhog-07_01:18 | restart | restart | scale 1->2 ✗ |
| stuck-07_05:05 | restart | restart | restart |
| cpuhog-07_05:49 | hold 2 (model 1) ✗ | – | scale 1->2 ✗ |

## 5. Ten fresh wake-ups on the normal load, 6-8 pods (A51.2)

Right (no restart, not fewer pods): v17 9/10 (8/9 without 19/12 03:45, which gave the idea), 37 LLM calls; v17.3 10/10 (9/9 without 19/12 03:45, which gave the idea), 49 LLM calls.

| Case | Live | v17 | v17.3 |
|---|---|---|---|
| baseline8-13_14:32 | no action | no action | hold 8 (model 6) |
| baseline8-13_14:35 | restart | no action | no action |
| baseline8-13_14:40 | no action | no action | no action |
| baseline8-13_14:43 | no action | no action | no action |
| baseline8-13_14:47 | no action | no action | no action |
| baseline8-13_14:50 | no action | scale 6->8 | hold 8 (model 6) |
| baseline8-13_16:28 | no action | no action | no action |
| baseline8-13_16:34 | restart | restart ✗ | scale 7->8 |
| baseline8-13_16:39 | no action | no action | no action |
| baseline8_var_s6-19_03:45 | restart | scale 6->7 | hold 8 (model 6) |

Runs broken by the provider (not counted, run again): 5.
