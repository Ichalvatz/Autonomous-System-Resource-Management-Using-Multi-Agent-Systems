# Agent v17 vs Kubernetes HPA (phase 2: NFRs at the ingress, request mix, open-model load)

Generated 2026-12-19 04:09 from the runs of campaign `v17-check-2026-12-18` only. Both strategies on the same deployment with the same readiness and liveness probes. Lower is better except correct provisioning.

# Normal load (k6/baseline8_var_s<seed>.js: 1 -> 8 -> 1 pods with +-, one seed per round)

2 runs from `results_nfr_baseline8_var.csv`.

| Metric | hpa (n=1) | llm-v17 (n=1) |
|---|---|---|
| NFR violation (s; p95 > 0.35 s or errors > 1%) | 30 | 120 |
|   of which p95 > 0.35 s (s) | 30 | 120 |
|   of which errors > 1% (s) | 0 | 0 |
| Failed requests (%) | 0 | 0 |
| p95 mean (s, ingress) | 0.174 | 0.175 |
| p95 over the run (s, k6 client) | 0.209 | 0.2 |
| Requests k6 could not start (dropped) | 0 | 0 |
| Replica-minutes (cost) | 324 | 314.5 |
| Correct provisioning (%) | 57.7 | 68.1 |
| Under-provisioned (s) | 220 | 60 |
| Over-provisioned (s) | 1600 | 1310 |
| Scale actions | 14 | 12 |
| Pods not ready (s) | 20 | 140 |
| Liveness restarts | 0 | 0 |
| Agent wake-ups | – | 1 |
|   verified STABLE | – | 1 |
|   re-wakes | – | 0 |
| LLM calls | – | 4 |

# Stuck dependency (POST /chaos/stuck at t = 4 min)

2 runs from `results_nfr_stuck.csv`. Every request of the old process waits 3 s for a leaked DB connection, then fails (503); its /ready fails, so the readiness probe takes it out of service. New pods are healthy: only a restart fixes the old process.

| Metric | hpa (n=1) | llm-v17 (n=1) |
|---|---|---|
| Recovery after the fault (s; NFRs met for 60 s) | never (1/1) | 110 |
| NFR violation after the fault (s) | 720 | 90 |
| Failed requests (%) | 74.39 | 4.69 |
| p95 over the run (s, k6 client) | 0.073 | 0.129 |
| Max replicas after the fault | 1 | 1 |
| Replica-minutes (cost) | 16.2 | 16.2 |
| Pods not ready (s) | 710 | 30 |
| Liveness restarts | 0 | 0 |
| Agent wake-ups | – | 1 |
|   verified STABLE | – | 1 |
|   re-wakes | – | 0 |
| LLM calls | – | 4 |

Agent wake-ups per run (time, actions, verification):

- 12-19 02:34: recovery 110 s; 02:39 restart (STABLE)

HPA replica changes per run (mm:ss from the start):

- 12-18 21:38: recovery never s; none; liveness restarts 0

# Runaway background job (POST /chaos/cpuhog at t = 4 min)

2 runs from `results_nfr_cpuhog.csv`. A never-ending job blocks the event loop 600 ms at a time: it looks like CPU overload at a fraction of the capacity; only a restart stops it. Measured at the ingress, the queueing behind the blocked loop is visible.

| Metric | hpa (n=1) | llm-v17 (n=1) |
|---|---|---|
| Recovery after the fault (s; NFRs met for 60 s) | never (1/1) | 110 |
| NFR violation after the fault (s) | 710 | 90 |
| Failed requests (%) | 0 | 0 |
| p95 over the run (s, k6 client) | 0.645 | 0.241 |
| Max replicas after the fault | 2 | 1 |
| Replica-minutes (cost) | 27.7 | 16.2 |
| Pods not ready (s) | 0 | 0 |
| Liveness restarts | 0 | 0 |
| Agent wake-ups | – | 1 |
|   verified STABLE | – | 1 |
|   re-wakes | – | 0 |
| LLM calls | – | 5 |

Agent wake-ups per run (time, actions, verification):

- 12-18 22:00: recovery 110 s; 22:05 restart (STABLE)

HPA replica changes per run (mm:ss from the start):

- 12-18 22:22: recovery never s; 04:40 1->2; liveness restarts 0

# Heavier requests (logins 10% -> 20% at t = 6 min, back at 20 min; k6/mixshift.js)

0 runs from `results_nfr_mixshift.csv`. The traffic changes in kind, not in amount (A40 §7): at 45 and 90 rps the right counts are 1 -> 2 -> 3 -> 2 -> 1 pods. The CPU HPA follows the CPU; v16's model counts requests, so it needs the agent's recalibration. Recovery and violation are counted from the change at 6:00; correct provisioning does not hold between 6:00 and 20:00.

| Metric |  |
|---|
| Recovery after the fault (s; NFRs met for 60 s) |  |
| NFR violation after the fault (s) |  |
| Failed requests (%) |  |
| p95 over the run (s, k6 client) |  |
| Max replicas after the fault |  |
| Replica-minutes (cost) |  |
| Pods not ready (s) |  |
| Liveness restarts |  |
| Agent wake-ups |  |
|   verified STABLE |  |
|   re-wakes |  |
| LLM calls |  |

# Slow node (a noisy neighbour next to the kind node from t = 7 min; k6/slownode.js, 120 rps)

0 runs from `results_nfr_slownode.csv`. Every pod runs slower and the CPU per request stays the same (A50): the model's 3 pods are no longer enough, a restart does not help, and the agent must keep more pods (a hold) and tell the administrator.

| Metric |  |
|---|
| Recovery after the fault (s; NFRs met for 60 s) |  |
| NFR violation after the fault (s) |  |
| Failed requests (%) |  |
| p95 over the run (s, k6 client) |  |
| Max replicas after the fault |  |
| Replica-minutes (cost) |  |
| Pods not ready (s) |  |
| Liveness restarts |  |
| Agent wake-ups |  |
|   verified STABLE |  |
|   re-wakes |  |
| LLM calls |  |

# Heavier requests to the end (logins 10% -> 20% at t = 6 min; k6/mixshift20.js, 20 min)

2 runs from `results_nfr_mixshift20.csv`. k6/mixshift.js cut at 20:00 (decision 10): the cause lasts to the end. Recovery and violation are counted from the change at 6:00; correct provisioning does not hold after it.

| Metric | hpa (n=1) | llm-v17 (n=1) |
|---|---|---|
| Recovery after the fault (s; NFRs met for 60 s) | 80 | 170 |
| NFR violation after the fault (s) | 60 | 380 |
| Failed requests (%) | 0 | 0.02 |
| p95 over the run (s, k6 client) | 0.2 | 0.637 |
| Max replicas after the fault | 3 | 4 |
| Replica-minutes (cost) | 39.7 | 38.2 |
| Pods not ready (s) | 10 | 20 |
| Liveness restarts | 0 | 0 |
| Agent wake-ups | – | 5 |
|   verified STABLE | – | 2 |
|   re-wakes | – | 2 |
| LLM calls | – | 22 |

Agent wake-ups per run (time, actions, verification):

- 12-18 22:44: recovery 170 s; 22:51 restart (UNSTABLE); 22:52 scale 1->2 (STABLE); 22:58 none; 23:00 scale 2->4 (UNSTABLE); 23:01 hold 4 (model 2) (STABLE)

HPA replica changes per run (mm:ss from the start):

- 12-18 23:10: recovery 80 s; 06:40 1->2, 14:10 2->3; liveness restarts 0

# Statistics (exact tests; small n)

- stuck: recovered, agent 1/1 vs hpa 0/1: one-sided Fisher exact p = 0.5000
- cpuhog: recovered, agent 1/1 vs hpa 0/1: one-sided Fisher exact p = 0.5000
- mixshift20: recovered, agent 1/1 vs hpa 1/1: one-sided Fisher exact p = 1.0000
- Faults pooled: agent 3/3 vs hpa 1/3: one-sided Fisher exact p = 0.20000
