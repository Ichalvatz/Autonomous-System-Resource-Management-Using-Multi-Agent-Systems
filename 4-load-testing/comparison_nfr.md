# Agent v15 vs Kubernetes HPA (phase 2: NFRs at the ingress, request mix, open-model load)

Generated 2026-11-23 07:49 from the runs of campaign `campaign-v15-2026-11-23` only. Both strategies on the same deployment with the same readiness and liveness probes. Lower is better except correct provisioning.

# Normal load (k6/baseline.js: 1 -> 2 -> 3 -> 2 -> 1 pods needed)

2 runs from `results_nfr.csv`.

| Metric | hpa (n=1) | llm-v15 (n=1) |
|---|---|---|
| NFR violation (s; p95 > 0.35 s or errors > 1%) | 0 | 0 |
|   of which p95 > 0.35 s (s) | 0 | 0 |
|   of which errors > 1% (s) | 0 | 0 |
| Failed requests (%) | 0 | 0 |
| p95 mean (s, ingress) | 0.147 | 0.159 |
| p95 over the run (s, k6 client) | 0.171 | 0.191 |
| Requests k6 could not start (dropped) | 0 | 0 |
| Replica-minutes (cost) | 138.2 | 129.7 |
| Correct provisioning (%) | 73.4 | 86 |
| Under-provisioned (s) | 20 | 60 |
| Over-provisioned (s) | 740 | 340 |
| Scale actions | 8 | 7 |
| Pods not ready (s) | 0 | 30 |
| Liveness restarts | 0 | 0 |
| Agent wake-ups | – | 7 |
|   verified STABLE | – | 7 |
|   re-wakes | – | 0 |
| LLM calls | – | 15 |

# Stuck dependency (POST /chaos/stuck at t = 4 min)

2 runs from `results_nfr_stuck.csv`. Every request of the old process waits 3 s for a leaked DB connection, then fails (503); its /ready fails, so the readiness probe takes it out of service. New pods are healthy: only a restart fixes the old process.

| Metric | hpa (n=1) | llm-v15 (n=1) |
|---|---|---|
| Recovery after the fault (s; NFRs met for 60 s) | never (1/1) | 120 |
| NFR violation after the fault (s) | 710 | 100 |
| Failed requests (%) | 74.23 | 5.85 |
| p95 over the run (s, k6 client) | 0.076 | 0.128 |
| Max replicas after the fault | 1 | 1 |
| Replica-minutes (cost) | 16.2 | 16.2 |
| Pods not ready (s) | 710 | 40 |
| Liveness restarts | 0 | 0 |
| Agent wake-ups | – | 1 |
|   verified STABLE | – | 1 |
|   re-wakes | – | 0 |
| LLM calls | – | 4 |

Agent wake-ups per run (time, actions, verification):

- 11-23 04:37: recovery 120 s; 04:42 restart (STABLE)

HPA replica changes per run (mm:ss from the start):

- 11-23 04:59: recovery never s; none; liveness restarts 0

# Runaway background job (POST /chaos/cpuhog at t = 4 min)

2 runs from `results_nfr_cpuhog.csv`. A never-ending job blocks the event loop 600 ms at a time: it looks like CPU overload at a fraction of the capacity; only a restart stops it. Measured at the ingress, the queueing behind the blocked loop is visible.

| Metric | hpa (n=1) | llm-v15 (n=1) |
|---|---|---|
| Recovery after the fault (s; NFRs met for 60 s) | never (1/1) | 100 |
| NFR violation after the fault (s) | 720 | 90 |
| Failed requests (%) | 0 | 0 |
| p95 over the run (s, k6 client) | 0.708 | 0.239 |
| Max replicas after the fault | 2 | 1 |
| Replica-minutes (cost) | 27.5 | 16.2 |
| Pods not ready (s) | 10 | 0 |
| Liveness restarts | 0 | 0 |
| Agent wake-ups | – | 1 |
|   verified STABLE | – | 1 |
|   re-wakes | – | 0 |
| LLM calls | – | 4 |

Agent wake-ups per run (time, actions, verification):

- 11-23 05:21: recovery 100 s; 05:25 restart (STABLE)

HPA replica changes per run (mm:ss from the start):

- 11-23 05:42: recovery never s; 04:50 1->2; liveness restarts 0

# Statistics (exact tests; small n)

- stuck: recovered, agent 1/1 vs hpa 0/1: one-sided Fisher exact p = 0.5000
- cpuhog: recovered, agent 1/1 vs hpa 0/1: one-sided Fisher exact p = 0.5000
- Faults pooled: agent 2/2 vs hpa 0/2: one-sided Fisher exact p = 0.16667
