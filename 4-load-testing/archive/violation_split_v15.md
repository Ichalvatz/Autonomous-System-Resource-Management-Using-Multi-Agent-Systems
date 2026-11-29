# Where the normal-load NFR violation of the v15 runs comes from

Generated 2026-11-27 14:35 by `violation_split_v15.py`. Valid runs of campaign-v15-* (no INVALID label). Each violating 10 s reading: over_capacity = load above the measured safe rate of the ready pods; after_change = pods enough, desired count changed in the last 60 s; capacity_enough = pods enough, no recent change. backend_p95_over_0.25 = the backend's own p95 (all pods) above the safe level at that reading.

| Run | Method | Start | Violation (s) | over capacity | after a change | capacity enough | backend p95 > 0.25 s | Examples (capacity enough) |
|---|---|---|---|---|---|---|---|---|
| eval_llm_20261123_0602 | llm-v15 | 11-23 06:04 | 0 | 0 | 0 | 0 | 0 |  |
| eval_hpa_20261123_0656 | hpa | 11-23 06:58 | 0 | 0 | 0 | 0 | 0 |  |
| eval_hpa_20261126_1233 | hpa | 11-26 12:35 | 0 | 0 | 0 | 0 | 0 |  |
| eval_hpa_20261126_1748 | hpa | 11-26 17:51 | 0 | 0 | 0 | 0 | 0 |  |
| eval_llm_20261126_2304 | llm-v15 | 11-26 23:06 | 100 | 30 | 70 | 0 | 0 |  |
| eval_llm_20261127_0042 | llm-v15 | 11-27 00:44 | 220 | 0 | 70 | 150 | 0 | 00:50:51 1 pods 36 rps 0.37 s; 00:51:01 1 pods 39 rps 0.42 s; 00:51:11 1 pods 43 rps 0.41 s |
| eval_llm_20261127_0139 | llm-v15 | 11-27 01:41 | 90 | 20 | 70 | 0 | 0 |  |
| eval_hpa_20261127_0232 | hpa | 11-27 02:35 | 110 | 0 | 100 | 10 | 0 | 02:47:53 2 pods 107 rps 0.37 s |
| eval_llm_20261127_0326 | llm-v15 | 11-27 03:29 | 40 | 10 | 30 | 0 | 0 |  |
| eval_hpa_20261127_0420 | hpa | 11-27 04:22 | 10 | 0 | 10 | 0 | 0 |  |

- hpa: 5 runs, violation 120 s = over capacity 0 + after a change 110 + capacity enough 10; backend p95 > 0.25 s in 0 s
- llm-v15: 5 runs, violation 450 s = over capacity 60 + after a change 240 + capacity enough 150; backend p95 > 0.25 s in 0 s
