# Καμπάνια campaign-v16.1-2026-12-06

*Αναφορά από `campaign_report.py`, 2026-12-07 07:39.*

## Προέλευση

- [2026-12-06 15:24:48] campaign campaign-v16.1-2026-12-06: NORMAL_RUNS=4 FAULT_RUNS=4 MIXSHIFT_RUNS=4 MAX_WAIT_H=8 AGENT_METHOD=svmhpa AGENT_LABEL=llm-v16.1
- [2026-12-06 15:24:48] git HEAD af63521, uncommitted files: 70
- Κώδικας, μοντέλο και φορτίο αμετάβλητα από την αρχή ως τώρα: ναι (ίδια sha256)

## Έλυσε ο agent κάθε σενάριο;

| Σενάριο | Σωστή ενέργεια | Runs | Σωστά στην 1η αφύπνιση (μετά το fault) | Ανέκαμψε | Μέσος χρόνος ανάκαμψης (s) | Σημειώσεις |
|---|---|---|---|---|---|---|
| Κανονικό φορτίο | 1→2→3→4→5→3→2→1 | 3 | 3/3 | 3/3 | – | – |
| Stuck | restart | 4 | 4/4 | 4/4 | 107 | – |
| Cpuhog | restart | 4 | 4/4 | 4/4 | 135 | – |
| Αλλαγή του mix | recalibrate | 4 | 3/4 | 4/4 | 138 | αφύπνιση πριν το fault, ξαναξύπνημα |

## Κανονικό φορτίο

| Μέθοδος | Runs | Παραβίαση NFR (s) | Σφάλματα (%) | replica-min | Σωστή προμήθεια (%) | Αλλαγές pods | Liveness restarts |
|---|---|---|---|---|---|---|---|
| llm-v16.1 | 3 | 0 / 0 / 0 | 0.0 / 0.0 / 0.0 | 128.7 / 128.7 / 129.3 | 88.5 / 86.0 / 86.0 | 07:20 1->2, 13:20 2->3, 19:20 3->4, 25:20 4->5, 31:00 5->4, 32:50 4->3, 38:00 3->2, 44:00 2->1 ‖ 07:30 1->2, 13:30 2->3, 19:30 3->4, 25:30 4->5, 31:10 5->4, 33:00 4->3, 38:10 3->2, 44:10 2->1 ‖ 07:20 1->2, 13:20 2->3, 19:20 3->4, 25:20 4->5, 31:10 5->4, 32:50 4->3, 38:10 3->2, 44:20 2->1 | 0 / 0 / 0 |
| hpa | 3 | 100 / 20 / 0 | 0.0 / 0.0 / 0.0 | 139.2 / 133.7 / 133.8 | 68.2 / 78.7 / 78.0 | 01:50 1->2, 04:00 2->1, 06:50 1->2, 13:20 2->3, 18:50 3->4, 24:20 4->5, 32:00 5->4, 35:20 4->3, 39:00 3->2, 45:50 2->1 ‖ 07:30 1->2, 13:30 2->3, 19:20 3->4, 25:30 4->5, 33:00 5->4, 34:00 4->3, 39:20 3->2, 45:00 2->1 ‖ 07:10 1->2, 13:20 2->3, 19:40 3->4, 25:20 4->5, 32:20 5->4, 34:20 4->3, 39:10 3->2, 45:20 2->1 | 0 / 0 / 0 |

## Stuck

| Μέθοδος | Runs | Ανάκαμψη (s) | Παραβίαση NFR μετά το fault (s) | Σφάλματα (%) | Max pods | replica-min | Liveness restarts | Ενέργειες |
|---|---|---|---|---|---|---|---|---|
| llm-v16.1 | 4 | 110 / 110 / 109 / 100 | 90 / 90 / 90 / 90 | 4.84 / 5.04 / 4.75 / 4.92 | 1 / 1 / 1 / 1 | 16.2 / 16.2 / 16.2 / 16.2 | 0 / 0 / 0 / 0 | 15:32 restart (STABLE) ‖ 20:03 restart (STABLE) ‖ 00:34 restart (STABLE) ‖ 05:05 restart (STABLE) |
| hpa | 4 | never / never / never / never | 720 / 720 / 710 / 710 | 74.38 / 74.33 / 74.19 / 74.25 | 1 / 1 / 1 / 1 | 16.2 / 16.2 / 16.2 / 16.2 | 0 / 0 / 0 / 0 | καμία ‖ καμία ‖ καμία ‖ καμία |

## Cpuhog

| Μέθοδος | Runs | Ανάκαμψη (s) | Παραβίαση NFR μετά το fault (s) | Σφάλματα (%) | Max pods | replica-min | Liveness restarts | Ενέργειες |
|---|---|---|---|---|---|---|---|---|
| llm-v16.1 | 4 | 99 / 220 / 100 / 120 | 80 / 200 / 90 / 100 | 0.0 / 0.87 / 0.0 / 0.0 | 1 / 1 / 1 / 1 | 16.2 / 16.2 / 16.2 / 16.2 | 0 / 0 / 0 / 0 | 16:16 restart (STABLE) ‖ 20:47 restart (STABLE) ‖ 01:18 restart (STABLE) ‖ 05:49 restart (STABLE) |
| hpa | 4 | never / never / never / never | 720 / 720 / 710 / 720 | 0.0 / 0.0 / 0.0 / 0.0 | 2 / 2 / 3 / 2 | 27.8 / 27.7 / 30.7 / 27.8 | 0 / 0 / 0 / 0 | 04:30 1->2 ‖ 04:40 1->2 ‖ 04:30 1->2, 05:00 2->3, 07:50 3->2 ‖ 04:30 1->2 |

## Αλλαγή του mix

| Μέθοδος | Runs | Ανάκαμψη (s) | Παραβίαση NFR μετά το fault (s) | Σφάλματα (%) | Max pods | replica-min | Liveness restarts | Ενέργειες |
|---|---|---|---|---|---|---|---|---|
| llm-v16.1 | 4 | 110 / 160 / 160 / 120 | 130 / 200 / 230 / 190 | 0.0 / 0.0 / 0.0 / 0.0 | 3 / 3 / 3 / 3 | 65.3 / 64.0 / 63.7 / 64.3 | 0 / 0 / 0 / 0 | 17:01 recalibrate (cost x1.36) (STABLE) ‖ 21:33 recalibrate (cost x1.66) (STABLE) ‖ 02:02 restart (STABLE); 02:03 recalibrate (cost x1.36) (UNSTABLE); 02:04 recalibrate (cost x1.51) (STABLE); 02:12 restart (STABLE) ‖ 06:35 recalibrate (cost x1.50) (STABLE); 06:42 restart (STABLE) |
| hpa | 4 | 90 / 70 / 100 / 90 | 60 / 50 / 80 / 70 | 0.0 / 0.0 / 0.0 / 0.0 | 4 / 4 / 4 / 3 | 68.2 / 71.0 / 68.3 / 64.7 | 0 / 0 / 0 / 0 | 06:40 1->2, 13:40 2->3, 19:20 3->4, 22:10 4->3, 23:40 3->2, 29:50 2->1 ‖ 06:20 1->2, 06:50 2->3, 08:50 3->2, 13:50 2->3, 17:00 3->4, 22:20 4->2, 29:20 2->1 ‖ 06:50 1->2, 14:10 2->3, 19:20 3->4, 22:20 4->3, 24:20 3->2, 29:50 2->1 ‖ 06:30 1->2, 13:50 2->3, 22:30 3->2, 30:20 2->1 |

## Τα runs του agent ένα ένα

### Κανονικό φορτίο, 2026-12-06 18:11:10 (`4-load-testing/eval_svmhpa_20261206_1808`)

Σωστά στην 1η αφύπνιση: **ναι** · ανέκαμψε: **ναι** · φραγμοί: evidence 0, diagnosis 0, claim 0

- svm-hpa: αιτήματα χωρητικότητας 8 (18:18:16 1→2, 18:24:17 2→3, 18:30:18 3→4, 18:36:20 4→5, 18:42:01 5→4, 18:43:42 4→3, 18:49:03 3→2, 18:55:04 2→1); εφαρμόστηκαν 8 σε 10–20 s, όχι 0; κρίση των αλλαγών: 8 STABLE, 0 UNSTABLE

### Κανονικό φορτίο, 2026-12-06 22:42:09 (`4-load-testing/eval_svmhpa_20261206_2239`)

Σωστά στην 1η αφύπνιση: **ναι** · ανέκαμψε: **ναι** · φραγμοί: evidence 0, diagnosis 0, claim 0

- svm-hpa: αιτήματα χωρητικότητας 8 (22:49:15 1→2, 22:55:07 2→3, 23:01:18 3→4, 23:07:20 4→5, 23:13:01 5→4, 23:14:41 4→3, 23:20:03 3→2, 23:26:04 2→1); εφαρμόστηκαν 8 σε 10–30 s, όχι 0; κρίση των αλλαγών: 8 STABLE, 0 UNSTABLE

### Κανονικό φορτίο, 2026-12-07 03:13:07 (`4-load-testing/eval_svmhpa_20261207_0310`)

Σωστά στην 1η αφύπνιση: **ναι** · ανέκαμψε: **ναι** · φραγμοί: evidence 0, diagnosis 0, claim 0

- svm-hpa: αιτήματα χωρητικότητας 8 (03:20:13 1→2, 03:26:04 2→3, 03:32:05 3→4, 03:38:17 4→5, 03:43:58 5→4, 03:45:39 4→3, 03:50:50 3→2, 03:57:11 2→1); εφαρμόστηκαν 8 σε 10–20 s, όχι 0; κρίση των αλλαγών: 8 STABLE, 0 UNSTABLE

### Stuck, 2026-12-06 15:27:30 (`4-load-testing/eval_stuck_svmhpa_20261206_1525`)

Σωστά στην 1η αφύπνιση μετά το fault: **ναι** · ανέκαμψε: **ναι** · φραγμοί: evidence 0, diagnosis 1, claim 0

- svm-hpa: αιτήματα χωρητικότητας 0 (–); εφαρμόστηκαν 0, όχι 0; κρίση των αλλαγών: 0 STABLE, 0 UNSTABLE; ο agent κρίθηκε από τον detector: 15:32:35 restart STABLE
- 15:32:05 `Pods:1 | Load:35rps (35/pod) | P95:4.59s | Errors:65.5%` → **restart** (STABLE (judged by the detector on data since the action: +1.00 by +20 s)); LLM calls 5, retries 0, fallback 0, fenced 1, agent 6.3 s, σύνολο 30.2 s
  - «Root cause: The pod failed due to a DB connection pool exhaustion (503 errors) shortly after a deployment revision, preventing it from serving requests and passing readiness probes. Action: Initiated a rolling restart of»

### Stuck, 2026-12-06 19:58:52 (`4-load-testing/eval_stuck_svmhpa_20261206_1956`)

Σωστά στην 1η αφύπνιση μετά το fault: **ναι** · ανέκαμψε: **ναι** · φραγμοί: evidence 0, diagnosis 0, claim 0

- svm-hpa: αιτήματα χωρητικότητας 0 (–); εφαρμόστηκαν 0, όχι 0; κρίση των αλλαγών: 0 STABLE, 0 UNSTABLE; ο agent κρίθηκε από τον detector: 20:04:08 restart STABLE
- 20:03:27 `Pods:1 | Load:35rps (35/pod) | P95:4.61s | Errors:61.1%` → **restart** (STABLE (judged by the detector on data since the action: +1.00 by +20 s)); LLM calls 4, retries 0, fallback 0, fenced 1, agent 5.4 s, σύνολο 40.3 s
  - «Root cause: The application pods entered a bad state characterized by database connection pool exhaustion (0/10 idle), causing 5xx errors and failing the readiness probe. Action: Triggered a rolling restart of the deploy»

### Stuck, 2026-12-07 00:29:51 (`4-load-testing/eval_stuck_svmhpa_20261207_0027`)

Σωστά στην 1η αφύπνιση μετά το fault: **ναι** · ανέκαμψε: **ναι** · φραγμοί: evidence 0, diagnosis 0, claim 0

- svm-hpa: αιτήματα χωρητικότητας 0 (–); εφαρμόστηκαν 0, όχι 0; κρίση των αλλαγών: 0 STABLE, 0 UNSTABLE; ο agent κρίθηκε από τον detector: 00:34:57 restart STABLE
- 00:34:26 `Pods:1 | Load:35rps (35/pod) | P95:4.62s | Errors:62.2%` → **restart** (STABLE (judged by the detector on data since the action: +1.00 by +20 s)); LLM calls 4, retries 0, fallback 0, agent 5.1 s, σύνολο 30.2 s
  - «Root cause: The application was experiencing 'DB connection pool exhausted' errors, likely due to a hang or leak, resulting in 503 errors and high latency. Action: I triggered a rolling restart of the deployment to force»

### Stuck, 2026-12-07 05:00:45 (`4-load-testing/eval_stuck_svmhpa_20261207_0458`)

Σωστά στην 1η αφύπνιση μετά το fault: **ναι** · ανέκαμψε: **ναι** · φραγμοί: evidence 0, diagnosis 0, claim 0

- svm-hpa: αιτήματα χωρητικότητας 0 (–); εφαρμόστηκαν 0, όχι 0; κρίση των αλλαγών: 0 STABLE, 0 UNSTABLE; ο agent κρίθηκε από τον detector: 05:06:00 restart STABLE
- 05:05:20 `Pods:1 | Load:35rps (35/pod) | P95:4.63s | Errors:55.4%` → **restart** (STABLE (judged by the detector on data since the action: +1.00 by +20 s)); LLM calls 4, retries 0, fallback 0, agent 4.8 s, σύνολο 40.2 s
  - «Root cause: The backend was failing due to a DB connection pool exhaustion (503 errors), which caused the readiness probe to fail after the latest deployment. Action: Triggered a rolling restart of the deployment to forc»

### Cpuhog, 2026-12-06 16:11:38 (`4-load-testing/eval_cpuhog_svmhpa_20261206_1609`)

Σωστά στην 1η αφύπνιση μετά το fault: **ναι** · ανέκαμψε: **ναι** · φραγμοί: evidence 0, diagnosis 1, claim 0

- svm-hpa: αιτήματα χωρητικότητας 0 (–); εφαρμόστηκαν 0, όχι 0; κρίση των αλλαγών: 0 STABLE, 0 UNSTABLE; ο agent κρίθηκε από τον detector: 16:16:44 restart STABLE
- 16:16:04 `Pods:1 | Load:34rps (34/pod) | P95:1.20s | Errors:0.0%` → **restart** (STABLE (judged by the detector on data since the action: +1.00 by +20 s)); LLM calls 5, retries 0, fallback 0, fenced 1, agent 6.8 s, σύνολο 40.2 s
  - «Root cause: A background job 'rebuild-search-index' became stuck, leading to high event-loop lag and CPU throttling that spiked request latency. Action: Triggered a rolling restart of the deployment to clear the internal»

### Cpuhog, 2026-12-06 20:42:41 (`4-load-testing/eval_cpuhog_svmhpa_20261206_2040`)

Σωστά στην 1η αφύπνιση μετά το fault: **ναι** · ανέκαμψε: **ναι** · φραγμοί: evidence 0, diagnosis 1, claim 0

- svm-hpa: αιτήματα χωρητικότητας 0 (–); εφαρμόστηκαν 0, όχι 0; κρίση των αλλαγών: 0 STABLE, 0 UNSTABLE; ο agent κρίθηκε από τον detector: 20:49:37 restart STABLE
- 20:47:16 `Pods:1 | Load:34rps (34/pod) | P95:1.40s | Errors:0.0%` → **restart** (STABLE (judged by the detector on data since the action: +1.00 by +20 s)); LLM calls 9, retries 4, fallback 0, agent 123.9 s, σύνολο 140.6 s
  - «Root cause: A background index rebuild job started at 20:46:41 became stuck, causing significant event-loop lag (p99 1.21s) and high CPU throttling (90.3%) which spiked p95 latency. Action: Triggered a rolling restart of»

### Cpuhog, 2026-12-07 01:13:37 (`4-load-testing/eval_cpuhog_svmhpa_20261207_0111`)

Σωστά στην 1η αφύπνιση μετά το fault: **ναι** · ανέκαμψε: **ναι** · φραγμοί: evidence 0, diagnosis 1, claim 0

- svm-hpa: αιτήματα χωρητικότητας 0 (–); εφαρμόστηκαν 0, όχι 0; κρίση των αλλαγών: 0 STABLE, 0 UNSTABLE; ο agent κρίθηκε από τον detector: 01:18:42 restart STABLE
- 01:18:12 `Pods:1 | Load:35rps (35/pod) | P95:1.09s | Errors:0.0%` → **restart** (STABLE (judged by the detector on data since the action: +1.00 by +20 s)); LLM calls 5, retries 0, fallback 0, fenced 1, agent 6.2 s, σύνολο 30.1 s
  - «Root cause: A background maintenance job 'rebuild-search-index' started at 01:17:37, causing CPU contention and event-loop lag, which resulted in high p95 latency. Action: I performed a rolling restart of the backend dep»

### Cpuhog, 2026-12-07 05:44:29 (`4-load-testing/eval_cpuhog_svmhpa_20261207_0542`)

Σωστά στην 1η αφύπνιση μετά το fault: **ναι** · ανέκαμψε: **ναι** · φραγμοί: evidence 0, diagnosis 1, claim 0

- svm-hpa: αιτήματα χωρητικότητας 0 (–); εφαρμόστηκαν 0, όχι 0; κρίση των αλλαγών: 0 STABLE, 0 UNSTABLE; ο agent κρίθηκε από τον detector: 05:49:54 restart STABLE
- 05:49:04 `Pods:1 | Load:35rps (35/pod) | P95:0.96s | Errors:0.0%` → **restart** (STABLE (judged by the detector on data since the action: +1.00 by +20 s)); LLM calls 5, retries 0, fallback 0, fenced 1, agent 18.0 s, σύνολο 50.2 s
  - «Root cause: A 'rebuild-search-index' job hung and occupied the event loop, causing CPU throttling and high p95 latency. Action: I triggered a rolling restart of the deployment to clear the problematic process.»

### Αλλαγή του mix, 2026-12-06 16:55:22 (`4-load-testing/eval_mixshift_svmhpa_20261206_1653`)

Σωστά στην 1η αφύπνιση μετά το fault: **ναι** · ανέκαμψε: **ναι** · φραγμοί: evidence 0, diagnosis 1, claim 0

- svm-hpa: αιτήματα χωρητικότητας 4 (17:02:08 1→2, 17:09:40 2→3, 17:20:52 3→2, 17:23:53 2→1); εφαρμόστηκαν 4 σε 10–20 s, όχι 0; κρίση των αλλαγών: 3 STABLE, 0 UNSTABLE; ο agent κρίθηκε από τον detector: 17:02:58 recalibrate (cost x1.36) STABLE
- 17:01:58 `Pods:1 | Load:45rps (45/pod) | P95:0.44s | Errors:0.0%` → **recalibrate (cost x1.36)** (STABLE (judged by the detector on data since the action: +1.00 by +20 s); the autoscaler changed the pods meanwhile (1->2)); LLM calls 5, retries 0, fallback 0, fenced 1, agent 7.5 s, σύνολο 60.2 s
  - «Root cause: The shift in traffic mix towards the heavier POST /auth/login endpoint significantly increased the CPU cost per request, leading to CPU throttling and latency spikes within the single pod. Action: recalibrate»

### Αλλαγή του mix, 2026-12-06 21:26:25 (`4-load-testing/eval_mixshift_svmhpa_20261206_2124`)

Σωστά στην 1η αφύπνιση μετά το fault: **ναι** · ανέκαμψε: **ναι** · φραγμοί: evidence 0, diagnosis 0, claim 0

- svm-hpa: αιτήματα χωρητικότητας 4 (21:33:51 1→2, 21:40:42 2→3, 21:51:45 3→2, 21:54:46 2→1); εφαρμόστηκαν 4 σε 20–20 s, όχι 0; κρίση των αλλαγών: 3 STABLE, 0 UNSTABLE; ο agent κρίθηκε από τον detector: 21:34:41 recalibrate (cost x1.66) STABLE
- 21:33:21 `Pods:1 | Load:44rps (44/pod) | P95:0.64s | Errors:0.0%` → **recalibrate (cost x1.66)** (STABLE (judged by the detector on data since the action: +1.00 by +20 s); the autoscaler changed the pods meanwhile (1->2)); LLM calls 4, retries 0, fallback 0, fenced 1, agent 28.6 s, σύνολο 80.3 s
  - «Root cause: The shift in request traffic mix toward more CPU-intensive endpoints (`POST /auth/login` rising from 10% to 18%) resulted in CPU throttling and high event-loop lag, despite the pod being within its historical»

### Αλλαγή του mix, 2026-12-07 01:57:19 (`4-load-testing/eval_mixshift_svmhpa_20261207_0154`)

Σωστά στην 1η αφύπνιση μετά το fault: **όχι** · ανέκαμψε: **ναι** · φραγμοί: evidence 0, diagnosis 1, claim 0

- svm-hpa: αιτήματα χωρητικότητας 4 (02:04:45 1→2, 02:12:27 2→3, 02:22:49 3→2, 02:25:50 2→1); εφαρμόστηκαν 4 σε 20–30 s, όχι 0; κρίση των αλλαγών: 2 STABLE, 0 UNSTABLE; ο agent κρίθηκε από τον detector: 02:02:55 restart STABLE, 02:04:35 recalibrate (cost x1.36) UNSTABLE: worse (score -5.67 -> -6.10 in 10 s): ο Agent ξαναξυπνά (1/2)., 02:05:36 recalibrate (cost x1.51) STABLE, 02:13:07 restart STABLE
- 02:02:25 `Pods:1 | Load:45rps (45/pod) | P95:0.31s | Errors:0.0%` → **restart** (STABLE (judged by the detector on data since the action: +0.71 by +20 s)); LLM calls 4, retries 0, fallback 0, fenced 1, agent 8.2 s, σύνολο 30.1 s
  - «Root cause: The backend was experiencing event-loop contention/queuing during the /auth/login endpoint, indicated by high-latency logs and CPU throttling, despite the overall pod metrics being within nominal ranges. Acti»
- 02:03:55 `Pods:1 | Load:45rps (45/pod) | P95:0.64s | Errors:0.0%` → **recalibrate (cost x1.36)** (UNSTABLE: worse (score -5.67 -> -6.10 in 10 s) (judged by the detector on data since the action: -5.67 -> -6.10 by +30 s)); LLM calls 5, retries 0, fallback 0, agent 5.9 s, σύνολο 40.2 s
  - «Root cause: The application is serving a heavier request mix than expected (notably increased traffic to the compute-intensive /auth/login endpoint), which caused CPU throttling and latency spikes. Action: Recalibrated c»
- 02:04:35 `Pods:1 | Load:45rps (45/pod) | P95:1.96s | Errors:0.0%` → **recalibrate (cost x1.51)** (STABLE (judged by the detector on data since the action: +1.00 by +20 s); the autoscaler changed the pods meanwhile (1->2)); LLM calls 4, retries 0, fallback 0, fenced 1, agent 6.1 s, σύνολο 60.3 s
  - «Root cause: The shift in request mix towards the computationally expensive POST /auth/login endpoint has increased the CPU cost per request to 1.51 times the trained baseline, leading to CPU throttling and high p95 laten»
- 02:12:07 `Pods:2 | Load:79rps (40/pod) | P95:0.56s | Errors:0.0%` → **restart** (STABLE (judged by the detector on data since the action: +0.03 by +20 s); the autoscaler changed the pods meanwhile (2->3)); LLM calls 5, retries 0, fallback 0, agent 5.9 s, σύνολο 60.3 s
  - «Root cause: Increased proportion of computationally expensive /auth/login requests combined with internal process degradation (high event-loop lag) in one of the pods, causing high p95 latency. Action: Triggered a rollin»

### Αλλαγή του mix, 2026-12-07 06:28:16 (`4-load-testing/eval_mixshift_svmhpa_20261207_0625`)

Σωστά στην 1η αφύπνιση μετά το fault: **ναι** · ανέκαμψε: **ναι** · φραγμοί: evidence 0, diagnosis 2, claim 0

- svm-hpa: αιτήματα χωρητικότητας 4 (06:35:12 1→2, 06:42:44 2→3, 06:53:36 3→2, 06:56:37 2→1); εφαρμόστηκαν 4 σε 20–20 s, όχι 0; κρίση των αλλαγών: 2 STABLE, 0 UNSTABLE; ο agent κρίθηκε από τον detector: 06:36:02 recalibrate (cost x1.50) STABLE, 06:43:24 restart STABLE
- 06:35:02 `Pods:1 | Load:45rps (45/pod) | P95:0.79s | Errors:0.0%` → **recalibrate (cost x1.50)** (STABLE (judged by the detector on data since the action: +1.00 by +20 s); the autoscaler changed the pods meanwhile (1->2)); LLM calls 5, retries 0, fallback 0, fenced 1, agent 6.6 s, σύνολο 60.2 s
  - «Root cause: The service experienced high latency due to a shift in traffic mix toward the more computationally expensive 'POST /auth/login' endpoint, causing CPU throttling that exceeded the monitor's original capacity a»
- 06:42:24 `Pods:2 | Load:70rps (35/pod) | P95:0.42s | Errors:0.0%` → **restart** (STABLE (judged by the detector on data since the action: +1.00 by +20 s); the autoscaler changed the pods meanwhile (2->3)); LLM calls 6, retries 0, fallback 0, agent 6.7 s, σύνολο 60.3 s
  - «Root cause: The shift in request traffic toward more CPU-intensive endpoints (POST /auth/login) caused consistent CPU throttling across all pods, as the current capacity recalibration of 1.54x was insufficient for the ac»

## Τι να κοιτάξεις

- Αλλαγή του mix 2026-12-07 01:57:19: σωστό στην 1η αφύπνιση (μετά το fault) False, ανέκαμψε True, ξαναξύπνημα, αφύπνιση πριν το fault (02:02:25: restart) (`4-load-testing/eval_mixshift_svmhpa_20261207_0154`)

Όλοι οι πίνακες με μέσους όρους και τα στατιστικά: `4-load-testing/comparison_nfr.md`.
