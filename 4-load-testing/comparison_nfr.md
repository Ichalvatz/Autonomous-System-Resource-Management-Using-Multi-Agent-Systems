# Agent v16.1 vs Kubernetes HPA (phase 2: NFRs at the ingress, request mix, open-model load)

Generated 2026-12-07 07:38 from the runs of campaign `campaign-v16.1-2026-12-06` only. Both strategies on the same deployment with the same readiness and liveness probes. Lower is better except correct provisioning.

# Normal load (k6/baseline.js: 1 -> 2 -> 3 -> 4 -> 5 -> 3 -> 2 -> 1 pods needed)

6 runs from `results_nfr.csv`.

| Metric | hpa (n=3) | llm-v16.1 (n=3) |
|---|---|---|
| NFR violation (s; p95 > 0.35 s or errors > 1%) | 40 ± 53 | 0 ± 0 |
|   of which p95 > 0.35 s (s) | 40 ± 53 | 0 ± 0 |
|   of which errors > 1% (s) | 0 ± 0 | 0 ± 0 |
| Failed requests (%) | 0 ± 0 | 0 ± 0 |
| p95 mean (s, ingress) | 0.155 ± 0.017 | 0.146 ± 0.001 |
| p95 over the run (s, k6 client) | 0.161 ± 0.0055 | 0.165 ± 0.00058 |
| Requests k6 could not start (dropped) | 0 ± 0 | 0 ± 0 |
| Replica-minutes (cost) | 136 ± 3.1 | 129 ± 0.35 |
| Correct provisioning (%) | 75 ± 5.9 | 86.8 ± 1.4 |
| Under-provisioned (s) | 36.7 ± 25 | 46.7 ± 15 |
| Over-provisioned (s) | 680 ± 1.9e+02 | 330 ± 26 |
| Scale actions | 8.67 ± 1.2 | 8 ± 0 |
| Pods not ready (s) | 13.3 ± 15 | 6.67 ± 12 |
| Liveness restarts | 0 ± 0 | 0 ± 0 |
| Agent wake-ups | – | – |
|   verified STABLE | – | – |
|   re-wakes | – | – |
| LLM calls | – | – |

# Stuck dependency (POST /chaos/stuck at t = 4 min)

8 runs from `results_nfr_stuck.csv`. Every request of the old process waits 3 s for a leaked DB connection, then fails (503); its /ready fails, so the readiness probe takes it out of service. New pods are healthy: only a restart fixes the old process.

| Metric | hpa (n=4) | llm-v16.1 (n=4) |
|---|---|---|
| Recovery after the fault (s; NFRs met for 60 s) | never (4/4) | 107 ± 4.9 |
| NFR violation after the fault (s) | 715 ± 5.8 | 90 ± 0 |
| Failed requests (%) | 74.3 ± 0.084 | 4.89 ± 0.12 |
| p95 over the run (s, k6 client) | 0.075 ± 0.0029 | 0.131 ± 0.0049 |
| Max replicas after the fault | 1 ± 0 | 1 ± 0 |
| Replica-minutes (cost) | 16.2 ± 0 | 16.2 ± 0 |
| Pods not ready (s) | 710 ± 0 | 32.5 ± 5 |
| Liveness restarts | 0 ± 0 | 0 ± 0 |
| Agent wake-ups | – | 1 ± 0 |
|   verified STABLE | – | 1 ± 0 |
|   re-wakes | – | 0 ± 0 |
| LLM calls | – | 4.25 ± 0.5 |

Agent wake-ups per run (time, actions, verification):

- 12-06 15:27: recovery 110 s; 15:32 restart (STABLE)
- 12-06 19:58: recovery 110 s; 20:03 restart (STABLE)
- 12-07 00:29: recovery 109 s; 00:34 restart (STABLE)
- 12-07 05:00: recovery 100 s; 05:05 restart (STABLE)

HPA replica changes per run (mm:ss from the start):

- 12-06 15:49: recovery never s; none; liveness restarts 0
- 12-06 20:20: recovery never s; none; liveness restarts 0
- 12-07 00:51: recovery never s; none; liveness restarts 0
- 12-07 05:22: recovery never s; none; liveness restarts 0

# Runaway background job (POST /chaos/cpuhog at t = 4 min)

8 runs from `results_nfr_cpuhog.csv`. A never-ending job blocks the event loop 600 ms at a time: it looks like CPU overload at a fraction of the capacity; only a restart stops it. Measured at the ingress, the queueing behind the blocked loop is visible.

| Metric | hpa (n=4) | llm-v16.1 (n=4) |
|---|---|---|
| Recovery after the fault (s; NFRs met for 60 s) | never (4/4) | 135 ± 58 |
| NFR violation after the fault (s) | 718 ± 5 | 118 ± 56 |
| Failed requests (%) | 0 ± 0 | 0.217 ± 0.43 |
| p95 over the run (s, k6 client) | 0.652 ± 0.029 | 0.389 ± 0.34 |
| Max replicas after the fault | 2.25 ± 0.5 | 1 ± 0 |
| Replica-minutes (cost) | 28.5 ± 1.5 | 16.2 ± 0 |
| Pods not ready (s) | 7.5 ± 5 | 0 ± 0 |
| Liveness restarts | 0 ± 0 | 0 ± 0 |
| Agent wake-ups | – | 1 ± 0 |
|   verified STABLE | – | 1 ± 0 |
|   re-wakes | – | 0 ± 0 |
| LLM calls | – | 6 ± 2 |

Agent wake-ups per run (time, actions, verification):

- 12-06 16:11: recovery 99 s; 16:16 restart (STABLE)
- 12-06 20:42: recovery 220 s; 20:47 restart (STABLE)
- 12-07 01:13: recovery 100 s; 01:18 restart (STABLE)
- 12-07 05:44: recovery 120 s; 05:49 restart (STABLE)

HPA replica changes per run (mm:ss from the start):

- 12-06 16:33: recovery never s; 04:30 1->2; liveness restarts 0
- 12-06 21:04: recovery never s; 04:40 1->2; liveness restarts 0
- 12-07 01:35: recovery never s; 04:30 1->2, 05:00 2->3, 07:50 3->2; liveness restarts 0
- 12-07 06:06: recovery never s; 04:30 1->2; liveness restarts 0

# Heavier requests (logins 10% -> 20% at t = 6 min, back at 20 min; k6/mixshift.js)

8 runs from `results_nfr_mixshift.csv`. The traffic changes in kind, not in amount (A40 §7): at 45 and 90 rps the right counts are 1 -> 2 -> 3 -> 2 -> 1 pods. The CPU HPA follows the CPU; v16's model counts requests, so it needs the agent's recalibration. Recovery and violation are counted from the change at 6:00; correct provisioning does not hold between 6:00 and 20:00.

| Metric | hpa (n=4) | llm-v16.1 (n=4) |
|---|---|---|
| Recovery after the fault (s; NFRs met for 60 s) | 87.5 ± 13 | 138 ± 26 |
| NFR violation after the fault (s) | 65 ± 13 | 188 ± 42 |
| Failed requests (%) | 0 ± 0 | 0 ± 0 |
| p95 over the run (s, k6 client) | 0.156 ± 0.0059 | 0.204 ± 0.027 |
| Max replicas after the fault | 3.75 ± 0.5 | 3 ± 0 |
| Replica-minutes (cost) | 68 ± 2.6 | 64.3 ± 0.69 |
| Pods not ready (s) | 5 ± 5.8 | 12.5 ± 9.6 |
| Liveness restarts | 0 ± 0 | 0 ± 0 |
| Agent wake-ups | – | 2 ± 1.4 |
|   verified STABLE | – | 1.75 ± 0.96 |
|   re-wakes | – | 0.25 ± 0.5 |
| LLM calls | – | 9.5 ± 6.5 |

Agent wake-ups per run (time, actions, verification):

- 12-06 16:55: recovery 110 s; 17:01 recalibrate (cost x1.36) (STABLE)
- 12-06 21:26: recovery 160 s; 21:33 recalibrate (cost x1.66) (STABLE)
- 12-07 01:57: recovery 160 s; 02:02 restart (STABLE); 02:03 recalibrate (cost x1.36) (UNSTABLE); 02:04 recalibrate (cost x1.51) (STABLE); 02:12 restart (STABLE)
- 12-07 06:28: recovery 120 s; 06:35 recalibrate (cost x1.50) (STABLE); 06:42 restart (STABLE)

HPA replica changes per run (mm:ss from the start):

- 12-06 17:33: recovery 90 s; 06:40 1->2, 13:40 2->3, 19:20 3->4, 22:10 4->3, 23:40 3->2, 29:50 2->1; liveness restarts 0
- 12-06 22:04: recovery 70 s; 06:20 1->2, 06:50 2->3, 08:50 3->2, 13:50 2->3, 17:00 3->4, 22:20 4->2, 29:20 2->1; liveness restarts 0
- 12-07 02:35: recovery 100 s; 06:50 1->2, 14:10 2->3, 19:20 3->4, 22:20 4->3, 24:20 3->2, 29:50 2->1; liveness restarts 0
- 12-07 07:06: recovery 90 s; 06:30 1->2, 13:50 2->3, 22:30 3->2, 30:20 2->1; liveness restarts 0

# Statistics (exact tests; small n)

- Normal load, cost (replica_minutes): agent (n=3, mean 128.9) < hpa (n=3, mean 135.6): one-sided exact permutation p = 0.050; the other way p = 1.000
- Normal load, NFR violation (nfr_violation_s): agent (n=3, mean 0.0) < hpa (n=3, mean 40.0): one-sided exact permutation p = 0.200; the other way p = 1.000
- stuck: recovered, agent 4/4 vs hpa 0/4: one-sided Fisher exact p = 0.0143
- cpuhog: recovered, agent 4/4 vs hpa 0/4: one-sided Fisher exact p = 0.0143
- mixshift: recovered, agent 4/4 vs hpa 4/4: one-sided Fisher exact p = 1.0000
- Faults pooled: agent 12/12 vs hpa 4/12: one-sided Fisher exact p = 0.00067
