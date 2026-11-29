# k6: do the virtual users wait when the system is slow? (A37)

194 runs with a k6 summary (`eval_*`, 2026-10-22 → 2026-11-27).

- Runs with dropped iterations: **5 of 194**; VUs in use at most 2678 (maxVUs 3000).

| Run | VUs in use (max) | Slowest request | p99 | Rate | Dropped | Of the requests |
|---|---|---|---|---|---|---|
| eval_hpa_20261108_2255 | 258 | 4.2 s | 0.43 s | 107.0 | 93 | 0.04% |
| eval_llm_20261023_1752 | 213 | 3.5 s | 0.61 s | 107.0 | 17 | 0.01% |
| eval_llm_20261027_0020 | 235 | 4.8 s | 1.04 s | 107.0 | 42 | 0.02% |
| eval_llm_20261028_0311 | 218 | 3.1 s | 0.61 s | 107.0 | 25 | 0.01% |
| eval_llm_20261126_1842 (INVALID) | 2678 | 55.0 s | 21.49 s | 117.1 | 2809 | 0.83% |

## The VUs in use follow the response time (v15 runs, 2026-11-23 → 27)

| Run | Scenario | VUs in use (max) | Slowest request | p99 | Rate (rps) | Dropped |
|---|---|---|---|---|---|---|
| eval_cpuhog_hpa_20261126_1211 | cpuhog | 43 | 2.54 s | 0.97 s | 35.2 | 0 |
| eval_cpuhog_llm_20261126_1727 | cpuhog | 44 | 2.82 s | 1.06 s | 35.2 | 0 |
| eval_cpuhog_llm_20261126_1412 | cpuhog | 46 | 2.82 s | 0.88 s | 35.2 | 0 |
| eval_cpuhog_llm_20261127_0020 | cpuhog | 46 | 3.26 s | 1.20 s | 35.2 | 0 |
| eval_cpuhog_hpa_20261123_0540 | cpuhog | 47 | 4.12 s | 1.19 s | 35.2 | 0 |
| eval_cpuhog_hpa_20261126_1350 | cpuhog | 48 | 2.75 s | 1.11 s | 35.2 | 0 |
| eval_cpuhog_hpa_20261126_1705 | cpuhog | 49 | 2.68 s | 1.06 s | 35.2 | 0 |
| eval_cpuhog_llm_20261123_0518 | cpuhog | 56 | 2.95 s | 1.03 s | 35.2 | 0 |
| eval_cpuhog_hpa_20261126_2058 | cpuhog | 58 | 3.59 s | 1.16 s | 35.2 | 0 |
| eval_cpuhog_llm_20261126_2120 | cpuhog | 64 | 4.41 s | 1.43 s | 35.2 | 0 |
| eval_hpa_20261126_1748 | normal | 41 | 1.21 s | 0.31 s | 118.1 | 0 |
| eval_hpa_20261123_0656 | normal | 45 | 1.25 s | 0.32 s | 118.1 | 0 |
| eval_hpa_20261126_1233 | normal | 45 | 1.23 s | 0.29 s | 118.1 | 0 |
| eval_llm_20261126_1527 (INVALID) | normal | 53 | 1.24 s | 0.33 s | 118.1 | 0 |
| eval_hpa_20261126_2141 (INVALID) | normal | 56 | 1.52 s | 0.34 s | 118.1 | 0 |
| eval_llm_20261127_0326 | normal | 62 | 1.30 s | 0.34 s | 118.1 | 0 |
| eval_llm_20261127_0139 | normal | 70 | 1.79 s | 0.34 s | 118.1 | 0 |
| eval_hpa_20261127_0232 | normal | 75 | 3.05 s | 0.45 s | 118.1 | 0 |
| eval_hpa_20261127_0420 | normal | 76 | 1.16 s | 0.32 s | 118.1 | 0 |
| eval_llm_20261123_0602 | normal | 77 | 1.75 s | 0.34 s | 118.1 | 0 |
| eval_hpa_20261126_1433 (INVALID) | normal | 78 | 2.45 s | 0.44 s | 118.1 | 0 |
| eval_llm_20261126_2304 | normal | 145 | 4.37 s | 0.42 s | 118.1 | 0 |
| eval_llm_20261127_0042 | normal | 152 | 3.84 s | 0.37 s | 118.1 | 0 |
| eval_llm_20261126_1842 (INVALID) | normal | 2678 | 55.00 s | 21.49 s | 117.1 | 2809 |
| eval_stuck_hpa_20261123_0456 | stuck | 106 | 3.03 s | 3.00 s | 35.2 | 0 |
| eval_stuck_hpa_20261126_1127 | stuck | 106 | 3.04 s | 3.00 s | 35.2 | 0 |
| eval_stuck_hpa_20261126_1327 | stuck | 106 | 3.04 s | 3.00 s | 35.2 | 0 |
| eval_stuck_hpa_20261126_1621 | stuck | 106 | 3.08 s | 3.00 s | 35.2 | 0 |
| eval_stuck_hpa_20261126_2014 | stuck | 106 | 3.09 s | 3.00 s | 35.2 | 0 |
| eval_stuck_llm_20261123_0435 | stuck | 106 | 3.02 s | 3.00 s | 35.2 | 0 |
| eval_stuck_llm_20261126_1149 | stuck | 106 | 3.06 s | 3.00 s | 35.2 | 0 |
| eval_stuck_llm_20261126_2036 | stuck | 106 | 3.02 s | 3.00 s | 35.2 | 0 |
| eval_stuck_llm_20261126_2358 | stuck | 106 | 3.08 s | 3.00 s | 35.2 | 0 |
| eval_stuck_llm_20261126_1643 | stuck | 107 | 3.09 s | 3.00 s | 35.2 | 0 |
