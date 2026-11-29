# Agent v15 vs Kubernetes HPA (phase 2: NFRs at the ingress, request mix, open-model load)

Generated 2026-11-27 05:14 from the runs of campaign `campaign-v15-2026-11-26` only. Both strategies on the same deployment with the same readiness and liveness probes. Lower is better except correct provisioning.

# Normal load (k6/baseline.js: 1 -> 2 -> 3 -> 4 -> 5 -> 3 -> 2 -> 1 pods needed)

8 runs from `results_nfr.csv`.

| Metric | hpa (n=4) | llm-v15 (n=4) |
|---|---|---|
| NFR violation (s; p95 > 0.35 s or errors > 1%) | 30 ± 54 | 112 ± 76 |
|   of which p95 > 0.35 s (s) | 30 ± 54 | 112 ± 76 |
|   of which errors > 1% (s) | 0 ± 0 | 0 ± 0 |
| Failed requests (%) | 0 ± 0 | 0 ± 0 |
| p95 mean (s, ingress) | 0.151 ± 0.012 | 0.179 ± 0.021 |
| p95 over the run (s, k6 client) | 0.177 ± 0.022 | 0.192 ± 0.015 |
| Requests k6 could not start (dropped) | 0 ± 0 | 0 ± 0 |
| Replica-minutes (cost) | 138 ± 3.3 | 130 ± 1.3 |
| Correct provisioning (%) | 72.9 ± 5.4 | 85 ± 2.2 |
| Under-provisioned (s) | 7.5 ± 9.6 | 77.5 ± 45 |
| Over-provisioned (s) | 768 ± 1.6e+02 | 352 ± 52 |
| Scale actions | 8 ± 0 | 7 ± 0 |
| Pods not ready (s) | 7.5 ± 9.6 | 27.5 ± 13 |
| Liveness restarts | 0 ± 0 | 0 ± 0 |
| Agent wake-ups | – | 7.5 ± 1 |
|   verified STABLE | – | 7 ± 0 |
|   re-wakes | – | 0 ± 0 |
| LLM calls | – | 15.2 ± 2.5 |

# Stuck dependency (POST /chaos/stuck at t = 4 min)

8 runs from `results_nfr_stuck.csv`. Every request of the old process waits 3 s for a leaked DB connection, then fails (503); its /ready fails, so the readiness probe takes it out of service. New pods are healthy: only a restart fixes the old process.

| Metric | hpa (n=4) | llm-v15 (n=4) |
|---|---|---|
| Recovery after the fault (s; NFRs met for 60 s) | never (4/4) | 125 ± 39 |
| NFR violation after the fault (s) | 715 ± 5.8 | 112 ± 34 |
| Failed requests (%) | 74.4 ± 0.11 | 7.17 ± 3.7 |
| p95 over the run (s, k6 client) | 0.0765 ± 0.0021 | 0.139 ± 0.0068 |
| Max replicas after the fault | 1 ± 0 | 1 ± 0 |
| Replica-minutes (cost) | 16.2 ± 0 | 16.2 ± 0 |
| Pods not ready (s) | 708 ± 5 | 50 ± 36 |
| Liveness restarts | 0 ± 0 | 0 ± 0 |
| Agent wake-ups | – | 1 ± 0 |
|   verified STABLE | – | 1 ± 0 |
|   re-wakes | – | 0 ± 0 |
| LLM calls | – | 4.25 ± 0.5 |

Agent wake-ups per run (time, actions, verification):

- 11-26 11:51: recovery 120 s; 11:56 restart (STABLE)
- 11-26 16:45: recovery 90 s; 16:50 restart (STABLE)
- 11-26 20:38: recovery 180 s; 20:43 restart (STABLE)
- 11-27 00:00: recovery 110 s; 00:05 restart (STABLE)

HPA replica changes per run (mm:ss from the start):

- 11-26 11:29: recovery never s; none; liveness restarts 0
- 11-26 13:29: recovery never s; none; liveness restarts 0
- 11-26 16:23: recovery never s; none; liveness restarts 0
- 11-26 20:16: recovery never s; none; liveness restarts 0

# Runaway background job (POST /chaos/cpuhog at t = 4 min)

8 runs from `results_nfr_cpuhog.csv`. A never-ending job blocks the event loop 600 ms at a time: it looks like CPU overload at a fraction of the capacity; only a restart stops it. Measured at the ingress, the queueing behind the blocked loop is visible.

| Metric | hpa (n=4) | llm-v15 (n=4) |
|---|---|---|
| Recovery after the fault (s; NFRs met for 60 s) | never (4/4) | 142 ± 48 |
| NFR violation after the fault (s) | 715 ± 5.8 | 125 ± 45 |
| Failed requests (%) | 0 ± 0 | 0.102 ± 0.2 |
| p95 over the run (s, k6 client) | 0.671 ± 0.036 | 0.483 ± 0.28 |
| Max replicas after the fault | 2 ± 0 | 1 ± 0 |
| Replica-minutes (cost) | 27.6 ± 0.12 | 16.2 ± 0 |
| Pods not ready (s) | 5 ± 5.8 | 0 ± 0 |
| Liveness restarts | 0 ± 0 | 0 ± 0 |
| Agent wake-ups | – | 1 ± 0 |
|   verified STABLE | – | 1 ± 0 |
|   re-wakes | – | 0 ± 0 |
| LLM calls | – | 4.5 ± 0.58 |

Agent wake-ups per run (time, actions, verification):

- 11-26 14:14: recovery 100 s; 14:18 restart (STABLE)
- 11-26 17:29: recovery 140 s; 17:34 restart (STABLE)
- 11-26 21:22: recovery 210 s; 21:27 restart (STABLE)
- 11-27 00:22: recovery 120 s; 00:27 restart (STABLE)

HPA replica changes per run (mm:ss from the start):

- 11-26 12:13: recovery never s; 04:40 1->2; liveness restarts 0
- 11-26 13:52: recovery never s; 04:50 1->2; liveness restarts 0
- 11-26 17:07: recovery never s; 04:40 1->2; liveness restarts 0
- 11-26 21:00: recovery never s; 04:50 1->2; liveness restarts 0

# Statistics (exact tests; small n)

- Normal load, cost (replica_minutes): agent (n=4, mean 129.8) < hpa (n=4, mean 137.8): one-sided exact permutation p = 0.014; the other way p = 1.000
- Normal load, NFR violation (nfr_violation_s): agent (n=4, mean 112.5) < hpa (n=4, mean 30.0): one-sided exact permutation p = 0.957; the other way p = 0.057
- stuck: recovered, agent 4/4 vs hpa 0/4: one-sided Fisher exact p = 0.0143
- cpuhog: recovered, agent 4/4 vs hpa 0/4: one-sided Fisher exact p = 0.0143
- Faults pooled: agent 8/8 vs hpa 0/8: one-sided Fisher exact p = 0.00008
