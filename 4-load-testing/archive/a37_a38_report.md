# The live runs of A37 / A38 (a37-a38-2026-11-27)

Generated 2026-11-28 01:18 by `a37_a38_report.py`. Reference: the valid runs of the v15 campaigns (campaign-v15-2026-11-23 and -26, labels llm-v15 / hpa). Violation split: over capacity / after a pod change (60 s) / capacity enough; model = over capacity or after a change with the backend's own p95 > 0.25 s (A37 rule 5). The backend's p95 is the handler's time only and stayed 0.08-0.10 s even with 1 pod above its break rate (A37, the p03325_d0.5 run), so model = 0 says nothing; over + change is the measure that attributes.

## Normal load (k6/baseline.js, 1→5→1, 48 min)

| Group | Run | Start | Battery s | Violation s (over / change / enough; model) | Cost | Correct % | Pod path | Wake-ups | Actions | UNSTABLE | LLM calls | By code | Left to HPA | Memory hits |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| llm-v15 (v15 campaigns) | eval_llm_20261123_0602 | 11-23 06:04 | 0 | 0 (0 / 0 / 0; 0) | 129.7 | 86.0 | 07:30 1->2, 13:20 2->3, 19:10 3->4, 25:30 4->5, 32:30 5->3, 38:10 3->2, 43:50 2->1 | 7 | scale 1->2 (STABLE); scale 2->3 (STABLE); scale 3->4 (STABLE); scale 4->5 (STABLE); scale 5->3 (STABLE); scale 3->2 (STABLE); scale 2->1 (STABLE) | 0 | 15 | 0 | 0 | 0 |
| hpa (v15 campaigns) | eval_hpa_20261123_0656 | 11-23 06:58 | 0 | 0 (0 / 0 / 0; 0) | 138.2 | 73.4 | 07:30 1->2, 13:00 2->3, 18:30 3->4, 25:00 4->5, 33:30 5->4, 36:10 4->3, 39:10 3->2, 45:10 2->1 | 0 | - | 0 | 0 | 0 | 0 | 0 |
| hpa (v15 campaigns) | eval_hpa_20261126_1233 | 11-26 12:35 | 0 | 0 (0 / 0 / 0; 0) | 136.2 | 75.1 | 06:50 1->2, 12:50 2->3, 18:00 3->4, 24:50 4->5, 32:00 5->4, 34:00 4->3, 39:30 3->2, 45:00 2->1 | 0 | - | 0 | 0 | 0 | 0 | 0 |
| hpa (v15 campaigns) | eval_hpa_20261126_1748 | 11-26 17:51 | 0 | 0 (0 / 0 / 0; 0) | 138.0 | 73.1 | 06:50 1->2, 12:40 2->3, 18:40 3->4, 25:10 4->5, 32:30 5->4, 35:40 4->3, 39:30 3->2, 45:30 2->1 | 0 | - | 0 | 0 | 0 | 0 | 0 |
| llm-v15 (v15 campaigns) | eval_llm_20261126_2304 | 11-26 23:06 | 0 | 100 (30 / 70 / 0; 0) | 128.3 | 87.0 | 07:40 1->2, 13:30 2->3, 19:10 3->4, 26:00 4->5, 32:20 5->3, 38:10 3->2, 43:40 2->1 | 7 | scale 1->2 (STABLE); scale 2->3 (STABLE); scale 3->4 (STABLE); scale 4->5 (STABLE); scale 5->3 (STABLE); scale 3->2 (STABLE); scale 2->1 (STABLE) | 0 | 14 | 0 | 0 | 6 |
| llm-v15 (v15 campaigns) | eval_llm_20261127_0042 | 11-27 00:44 | 0 | 220 (0 / 70 / 150; 0) | 131.2 | 85.3 | 06:40 1->2, 12:40 2->3, 19:20 3->4, 25:40 4->5, 32:30 5->3, 38:20 3->2, 44:00 2->1 | 9 | scale 1->2 (STABLE); scale 2->3 (STABLE); scale 3->4 (STABLE); scale 4->5 (STABLE); scale 5->3 (STABLE); scale 3->2 (STABLE); scale 2->1 (STABLE) | 0 | 19 | 0 | 0 | 5 |
| llm-v15 (v15 campaigns) | eval_llm_20261127_0139 | 11-27 01:41 | 0 | 90 (20 / 70 / 0; 0) | 129.3 | 85.7 | 07:40 1->2, 13:30 2->3, 19:20 3->4, 25:30 4->5, 32:30 5->3, 38:20 3->2, 43:50 2->1 | 7 | scale 1->2 (STABLE); scale 2->3 (STABLE); scale 3->4 (STABLE); scale 4->5 (STABLE); scale 5->3 (STABLE); scale 3->2 (STABLE); scale 2->1 (STABLE) | 0 | 14 | 0 | 0 | 6 |
| hpa (v15 campaigns) | eval_hpa_20261127_0232 | 11-27 02:35 | 0 | 110 (0 / 100 / 10; 0) | 142.3 | 65.3 | 07:20 1->2, 12:50 2->3, 15:20 3->4, 25:20 4->5, 32:50 5->4, 37:30 4->3, 39:20 3->2, 45:20 2->1 | 0 | - | 0 | 0 | 0 | 0 | 0 |
| llm-v15 (v15 campaigns) | eval_llm_20261127_0326 | 11-27 03:29 | 0 | 40 (10 / 30 / 0; 0) | 130.3 | 81.8 | 07:40 1->2, 13:40 2->3, 19:50 3->4, 25:30 4->5, 33:20 5->3, 38:30 3->2, 43:40 2->1 | 7 | scale 1->2 (STABLE); scale 2->3 (STABLE); scale 3->4 (STABLE); scale 4->5 (STABLE); scale 5->3 (STABLE); scale 3->2 (STABLE); scale 2->1 (STABLE) | 0 | 14 | 0 | 0 | 7 |
| hpa (v15 campaigns) | eval_hpa_20261127_0420 | 11-27 04:22 | 0 | 10 (0 / 10 / 0; 0) | 134.8 | 78.0 | 07:00 1->2, 13:30 2->3, 18:50 3->4, 25:20 4->5, 32:30 5->4, 34:00 4->3, 39:20 3->2, 45:30 2->1 | 0 | - | 0 | 0 | 0 | 0 | 0 |
| llm-v15-cand-p025_d0.5 | eval_llm_20261127_1439 | 11-27 14:42 | 0 | 20 (0 / 20 / 0; 0) | 132.2 | 81.8 | 07:30 1->2, 13:30 2->3, 19:30 3->4, 25:30 4->5, 31:50 5->4, 33:00 4->5, 34:00 5->3, 38:20 3->2, 44:50 2->1 | 8 | scale 1->2 (STABLE); scale 2->3 (STABLE); scale 3->4 (STABLE); scale 4->5 (STABLE); scale 5->4; rollback to 5 (UNSTABLE); scale 5->3 (STABLE); scale 3->2 (STABLE); scale 2->1 (STABLE) | 1 | 17 | 0 | 0 | 0 |
| llm-v15-cand-p025_d0.5 | eval_llm_20261127_1543 | 11-27 15:46 | 0 | 100 (30 / 70 / 0; 0) | 129.3 | 80.1 | 08:00 1->2, 13:50 2->3, 19:40 3->4, 25:20 4->5, 31:30 5->4, 33:00 4->3, 38:50 3->2, 44:40 2->1 | 8 | scale 1->2 (STABLE); scale 2->3 (STABLE); scale 3->4 (STABLE); scale 4->5 (STABLE); scale 5->4 (STABLE); scale 4->3 (STABLE); scale 3->2 (STABLE); scale 2->1 (STABLE) | 0 | 19 | 0 | 0 | 6 |
| llm-v15-cand-p03325_d0.5 | eval_llm_20261127_1649 | 11-27 16:52 | 0 | 140 (30 / 110 / 0; 0) | 124.3 | 79.7 | 08:00 1->2, 14:20 2->3, 20:30 3->4, 26:50 4->5, 31:10 5->4, 32:30 4->3, 37:40 3->2, 44:30 2->1 | 8 | scale 1->2 (STABLE); scale 2->3 (STABLE); scale 3->4 (STABLE); scale 4->5 (STABLE); scale 5->4 (STABLE); scale 4->3 (STABLE); scale 3->2 (STABLE); scale 2->1 (STABLE) | 0 | 19 | 0 | 0 | 0 |
| llm-v15-afterhpa | eval_hybrid_20261127_1749 | 11-27 17:52 | 0 | 0 (0 / 0 / 0; 0) | 137.5 | 74.8 | 07:10 1->2, 13:00 2->3, 19:10 3->4, 24:10 4->5, 33:00 5->4, 34:40 4->3, 39:30 3->2, 45:40 2->1 | 0 | - | 0 | 0 | 0 | 26 | 0 |
| llm-v15-rulefirst | eval_llm_20261127_1932 | 11-27 19:34 | 0 | 0 (0 / 0 / 0; 0) | 129.2 | 85.7 | 07:40 1->2, 13:30 2->3, 19:20 3->4, 25:40 4->5, 32:30 5->3, 38:20 3->2, 43:50 2->1 | 7 | scale 1->2 (STABLE); scale 2->3 (STABLE); scale 3->4 (STABLE); scale 4->5 (STABLE); scale 5->3 (STABLE); scale 3->2 (STABLE); scale 2->1 (STABLE) | 0 | 0 | 7 | 0 | 0 |
| llm-v15-episode | eval_llm_20261127_2026 | 11-27 20:29 | 0 | 160 (10 / 60 / 90; 30) | 129.3 | 86.7 | 06:50 1->2, 13:30 2->3, 19:30 3->4, 25:40 4->5, 32:20 5->3, 38:20 3->2, 43:40 2->1 | 8 | scale 1->2 (UNSTABLE); restart (STABLE); scale 2->3 (STABLE); scale 3->4 (STABLE); scale 4->5 (STABLE); scale 5->3 (STABLE); scale 3->2 (STABLE); scale 2->1 (STABLE) | 1 | 18 | 0 | 0 | 0 |
| llm-v15-episode | eval_llm_20261127_2120 | 11-27 21:23 | 0 | 240 (50 / 90 / 100; 50) | 127.8 | 84.3 | 06:50 1->2, 13:50 2->3, 19:30 3->4, 26:40 4->5, 32:20 5->3, 38:10 3->2, 43:40 2->1 | 8 | scale 1->2 (UNSTABLE); restart (STABLE); scale 2->3 (STABLE); scale 3->4 (STABLE); scale 4->5 (STABLE); scale 5->3 (STABLE); scale 3->2 (STABLE); scale 2->1 (STABLE) | 1 | 20 | 0 | 0 | 7 |
| llm-v15-prompt-examples | eval_llm_20261127_2220 | 11-27 22:22 | 0 | 630 (630 / 0 / 0; 150) | 109.3 | 64.0 | 07:30 1->2, 13:40 2->3, 38:20 3->2, 44:00 2->1 | 14 | scale 1->2 (STABLE); scale 2->3 (STABLE); restart (STABLE); scale 3->2 (STABLE); scale 2->1 (STABLE) | 0 | 46 | 0 | 0 | 0 |
| llm-v15-rulefirst-hog | eval_llm_20261127_2320 | 11-27 23:23 | 0 | 140 (0 / 70 / 70; 30) | 129.3 | 88.1 | 06:50 1->2, 13:30 2->3, 19:20 3->4, 25:30 4->5, 32:10 5->3, 38:20 3->2, 43:40 2->1 | 8 | scale 1->2 (UNSTABLE); restart (STABLE); scale 2->3 (STABLE); scale 3->4 (STABLE); scale 4->5 (STABLE); scale 5->3 (STABLE); scale 3->2 (STABLE); scale 2->1 (STABLE) | 1 | 4 | 7 | 0 | 0 |
| llm-v15-prompt-examples-doc5 | eval_llm_20261128_0027 | 11-28 00:29 | 0 | 110 (40 / 60 / 10; 0) | 129.5 | 85.0 | 07:30 1->2, 13:20 2->3, 19:30 3->4, 25:30 4->5, 32:30 5->3, 38:20 3->2, 43:50 2->1 | 7 | scale 1->2 (STABLE); scale 2->3 (STABLE); scale 3->4 (STABLE); scale 4->5 (STABLE); scale 5->3 (STABLE); scale 3->2 (STABLE); scale 2->1 (STABLE) | 0 | 14 | 0 | 0 | 0 |

| Group | Runs | Cost (mean ± sd) | p (cost < v15) | Violation s (mean) | Over + change s (mean) | Model violation s (sum) | UNSTABLE | LLM calls per run | Wake-ups per run |
|---|---|---|---|---|---|---|---|---|---|
| llm-v15 (v15 campaigns) | 5 | 129.8 ± 1.1 | – | 90 | 60 | 0 | 0 | 15.2 | 7.4 |
| hpa (v15 campaigns) | 5 | 137.9 ± 2.8 | – | 24 | 22 | 0 | 0 | 0.0 | 0.0 |
| llm-v15-cand-p025_d0.5 | 2 | 130.8 ± 2.1 | 0.857 | 60 | 60 | 0 | 1 | 18.0 | 8.0 |
| llm-v15-cand-p03325_d0.5 | 1 | 124.3 | 0.167 | 140 | 140 | 0 | 0 | 19.0 | 8.0 |
| llm-v15-afterhpa | 1 | 137.5 | 1.000 | 0 | 0 | 0 | 0 | 0.0 | 0.0 |
| llm-v15-rulefirst | 1 | 129.2 | 0.333 | 0 | 0 | 0 | 0 | 0.0 | 7.0 |
| llm-v15-episode | 2 | 128.6 ± 1.1 | 0.143 | 200 | 105 | 80 | 2 | 19.0 | 8.0 |
| llm-v15-prompt-examples | 1 | 109.3 | 0.167 | 630 | 630 | 150 | 0 | 46.0 | 14.0 |
| llm-v15-rulefirst-hog | 1 | 129.3 | 0.500 | 140 | 70 | 30 | 1 | 4.0 | 8.0 |
| llm-v15-prompt-examples-doc5 | 1 | 129.5 | 0.500 | 110 | 100 | 0 | 0 | 14.0 | 7.0 |

## Faults (stuck, cpuhog at t = 4 min)

| Group | Scenario | Run | Battery s | Recovery s | Errors % | Cost | Pod path | Wake-ups (first after the fault) | Actions | LLM calls | Left to HPA |
|---|---|---|---|---|---|---|---|---|---|---|---|
| llm-v15 (v15 campaigns) | stuck | eval_stuck_llm_20261123_0435 | 0 | 120 | 5.85 | 16.2 |  | 1 (+39 s) | restart (STABLE) | 4 | 0 |
| hpa (v15 campaigns) | stuck | eval_stuck_hpa_20261123_0456 | 0 | never | 74.23 | 16.2 |  | 0 (-) | - | 0 | 0 |
| hpa (v15 campaigns) | stuck | eval_stuck_hpa_20261126_1127 | 0 | never | 74.5 | 16.2 |  | 0 (-) | - | 0 | 0 |
| llm-v15 (v15 campaigns) | stuck | eval_stuck_llm_20261126_1149 | 0 | 120 | 6.6 | 16.2 |  | 1 (+29 s) | restart (STABLE) | 4 | 0 |
| hpa (v15 campaigns) | stuck | eval_stuck_hpa_20261126_1327 | 0 | never | 74.36 | 16.2 |  | 0 (-) | - | 0 | 0 |
| hpa (v15 campaigns) | stuck | eval_stuck_hpa_20261126_1621 | 0 | never | 74.23 | 16.2 |  | 0 (-) | - | 0 | 0 |
| llm-v15 (v15 campaigns) | stuck | eval_stuck_llm_20261126_1643 | 0 | 90 | 4.04 | 16.2 |  | 1 (+29 s) | restart (STABLE) | 4 | 0 |
| hpa (v15 campaigns) | stuck | eval_stuck_hpa_20261126_2014 | 0 | never | 74.41 | 16.2 |  | 0 (-) | - | 0 | 0 |
| llm-v15 (v15 campaigns) | stuck | eval_stuck_llm_20261126_2036 | 0 | 180 | 12.51 | 16.2 |  | 1 (+40 s) | restart (STABLE) | 5 | 0 |
| llm-v15 (v15 campaigns) | stuck | eval_stuck_llm_20261126_2358 | 0 | 110 | 5.53 | 16.2 |  | 1 (+30 s) | restart (STABLE) | 4 | 0 |
| llm-v15-afterhpa | stuck | eval_stuck_hybrid_20261127_1843 | 0 | 110 | 5.72 | 16.2 |  | 1 (+39 s) | restart (STABLE) | 4 | 0 |
| llm-v15 (v15 campaigns) | cpuhog | eval_cpuhog_llm_20261123_0518 | 0 | 100 | 0.0 | 16.2 |  | 1 (+30 s) | restart (STABLE) | 4 | 0 |
| hpa (v15 campaigns) | cpuhog | eval_cpuhog_hpa_20261123_0540 | 0 | never | 0.0 | 27.5 | 04:50 1->2 | 0 (-) | - | 0 | 0 |
| hpa (v15 campaigns) | cpuhog | eval_cpuhog_hpa_20261126_1211 | 0 | never | 0.0 | 27.7 | 04:40 1->2 | 0 (-) | - | 0 | 0 |
| hpa (v15 campaigns) | cpuhog | eval_cpuhog_hpa_20261126_1350 | 0 | never | 0.0 | 27.5 | 04:50 1->2 | 0 (-) | - | 0 | 0 |
| llm-v15 (v15 campaigns) | cpuhog | eval_cpuhog_llm_20261126_1412 | 0 | 100 | 0.0 | 16.2 |  | 1 (+29 s) | restart (STABLE) | 4 | 0 |
| hpa (v15 campaigns) | cpuhog | eval_cpuhog_hpa_20261126_1705 | 0 | never | 0.0 | 27.7 | 04:40 1->2 | 0 (-) | - | 0 | 0 |
| llm-v15 (v15 campaigns) | cpuhog | eval_cpuhog_llm_20261126_1727 | 0 | 140 | 0.0 | 16.2 |  | 1 (+39 s) | restart (STABLE) | 4 | 0 |
| hpa (v15 campaigns) | cpuhog | eval_cpuhog_hpa_20261126_2058 | 0 | never | 0.0 | 27.5 | 04:50 1->2 | 0 (-) | - | 0 | 0 |
| llm-v15 (v15 campaigns) | cpuhog | eval_cpuhog_llm_20261126_2120 | 0 | 210 | 0.0 | 16.2 |  | 1 (+39 s) | restart (STABLE) | 5 | 0 |
| llm-v15 (v15 campaigns) | cpuhog | eval_cpuhog_llm_20261127_0020 | 0 | 120 | 0.41 | 16.2 |  | 1 (+39 s) | restart (STABLE) | 5 | 0 |
| llm-v15-afterhpa | cpuhog | eval_cpuhog_hybrid_20261127_1910 | 0 | 100 | 0.0 | 16.2 |  | 1 (+30 s) | restart (STABLE) | 4 | 0 |

## Normal load + cpuhog at 6:00 of k6 (memory as an episode; rule-first, A38 4.3)

| Group | Run | Fault at | After the fault: each wake-up (+s, memory hit, actions, verdict) | Fault → STABLE restart |
|---|---|---|---|---|
| llm-v15-episode | eval_llm_20261127_2026 | 20:35:14 | +38 s mem False scale 1->2 (UNSTABLE); +106 s mem False restart (STABLE); +439 s mem False scale 2->3 (STABLE); +799 s mem False scale 3->4 (STABLE); +1162 s mem False scale 4->5 (STABLE); +1565 s mem False scale 5->3 (STABLE); +1930 s mem False scale 3->2 (STABLE); +2253 s mem False scale 2->1 (STABLE) | 148 s |
| llm-v15-episode | eval_llm_20261127_2120 | 21:29:13 | +38 s mem False scale 1->2 (UNSTABLE); +112 s mem True restart (STABLE); +441 s mem True scale 2->3 (STABLE); +795 s mem True scale 3->4 (STABLE); +1160 s mem True scale 4->5 (STABLE); +1569 s mem True scale 5->3 (STABLE); +1922 s mem True scale 3->2 (STABLE); +2255 s mem True scale 2->1 (STABLE) | 180 s |
| llm-v15-rulefirst-hog | eval_llm_20261127_2320 | 23:29:18 | +38 s mem False scale 1->2 (UNSTABLE); +87 s mem False restart (STABLE); +438 s mem False scale 2->3 (STABLE); +792 s mem False scale 3->4 (STABLE); +1162 s mem False scale 4->5 (STABLE); +1563 s mem False scale 5->3 (STABLE); +1927 s mem False scale 3->2 (STABLE); +2251 s mem False scale 2->1 (STABLE) | 127 s |

Reference (v14, 18/11, memory on as usual): run 1 scale 1→2 → UNSTABLE → restart, 2:15; run 2 restart at once, 1:23.
