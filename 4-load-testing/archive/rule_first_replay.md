# A deterministic rule before the LLM, replayed on agent v15's wake-ups (A38, 4.3)

The rule = the prompt's step 2A by code: minimum ≠ current and every pod ready (a scale-down also needs p95 < 0.35 s and errors < 1%) → scale to the minimum (±2), no LLM; anything else and a re-wake after UNSTABLE → the LLM.

## Valid runs (the round of 23/11 and the campaign of 26–27/11)

- Wake-ups: 47; the rule fires at **35**, the same action as the LLM at **35/35**.
- LLM calls: 119 in all; the rule would save **71** (60%), and 272 s of agent time (median 3.2 s per wake-up, max 55.4 s).
- To the LLM: 12 wake-ups: fault cpuhog 5, fault stuck 5, minimum = current 2.

| Run | At | Scenario | Pods (ready) | Minimum | p95 | LLM did | Verdict | Rule | Calls | Agent s |
|---|---|---|---|---|---|---|---|---|---|---|
| cpuhog_llm_20261123_0518 | 05:25:31 | cpuhog | 1 (1) | 1 | 1.54 | restart | STABLE | LLM | 4 | 12.2 |
| cpuhog_llm_20261126_1412 | 14:18:56 | cpuhog | 1 (1) | 1 | 1.13 | restart | STABLE | LLM | 4 | 20.5 |
| cpuhog_llm_20261126_1727 | 17:34:09 | cpuhog | 1 (1) | 1 | 1.40 | restart | STABLE | LLM | 4 | 32.4 |
| cpuhog_llm_20261126_2120 | 21:27:11 | cpuhog | 1 (1) | 1 | 1.72 | restart | STABLE | LLM | 5 | 103.1 |
| cpuhog_llm_20261127_0020 | 00:27:23 | cpuhog | 1 (1) | 1 | 1.55 | restart | STABLE | LLM | 5 | 11.4 |
| llm_20261123_0602 | 06:12:01 | normal | 1 (1) | 2 | 0.31 | scale 1->2 | STABLE | scale 1->2 ✓ | 2 | 3.1 |
| llm_20261123_0602 | 06:17:51 | normal | 2 (2) | 3 | 0.25 | scale 2->3 | STABLE | scale 2->3 ✓ | 2 | 2.5 |
| llm_20261123_0602 | 06:23:41 | normal | 3 (3) | 4 | 0.27 | scale 3->4 | STABLE | scale 3->4 ✓ | 2 | 2.3 |
| llm_20261123_0602 | 06:30:01 | normal | 4 (4) | 5 | 0.26 | scale 4->5 | STABLE | scale 4->5 ✓ | 2 | 2.8 |
| llm_20261123_0602 | 06:36:58 | normal | 5 (5) | 3 | 0.09 | scale 5->3 | STABLE | scale 5->3 ✓ | 2 | 3.3 |
| llm_20261123_0602 | 06:42:43 | normal | 3 (3) | 2 | 0.09 | scale 3->2 | STABLE | scale 3->2 ✓ | 2 | 3.2 |
| llm_20261123_0602 | 06:48:17 | normal | 2 (2) | 1 | 0.09 | scale 2->1 | STABLE | scale 2->1 ✓ | 3 | 10.0 |
| llm_20261126_2304 | 23:14:13 | normal | 1 (1) | 2 | 0.30 | scale 1->2 | STABLE | scale 1->2 ✓ | 2 | 2.6 |
| llm_20261126_2304 | 23:20:03 | normal | 2 (2) | 3 | 0.36 | scale 2->3 | STABLE | scale 2->3 ✓ | 2 | 4.9 |
| llm_20261126_2304 | 23:25:49 | normal | 3 (3) | 4 | 0.30 | scale 3->4 | STABLE | scale 3->4 ✓ | 2 | 2.4 |
| llm_20261126_2304 | 23:31:56 | normal | 4 (4) | 5 | 0.28 | scale 4->5 | STABLE | scale 4->5 ✓ | 2 | 39.1 |
| llm_20261126_2304 | 23:38:53 | normal | 5 (5) | 3 | 0.10 | scale 5->3 | STABLE | scale 5->3 ✓ | 2 | 2.3 |
| llm_20261126_2304 | 23:44:46 | normal | 3 (3) | 2 | 0.09 | scale 3->2 | STABLE | scale 3->2 ✓ | 2 | 2.1 |
| llm_20261126_2304 | 23:50:20 | normal | 2 (2) | 1 | 0.09 | scale 2->1 | STABLE | scale 2->1 ✓ | 2 | 15.1 |
| llm_20261127_0042 | 00:51:12 | normal | 1 (1) | 2 | 0.41 | scale 1->2 | STABLE | scale 1->2 ✓ | 2 | 5.9 |
| llm_20261127_0042 | 00:53:05 | normal | 2 (2) | 2 | 1.22 | no action | - | LLM | 2 | 35.3 |
| llm_20261127_0042 | 00:57:11 | normal | 2 (2) | 3 | 0.30 | scale 2->3 | STABLE | scale 2->3 ✓ | 2 | 3.6 |
| llm_20261127_0042 | 00:58:52 | normal | 3 (3) | 3 | 0.37 | no action | - | LLM | 3 | 5.3 |
| llm_20261127_0042 | 01:03:58 | normal | 3 (3) | 4 | 0.26 | scale 3->4 | STABLE | scale 3->4 ✓ | 2 | 4.5 |
| llm_20261127_0042 | 01:10:14 | normal | 4 (4) | 5 | 0.26 | scale 4->5 | STABLE | scale 4->5 ✓ | 2 | 1.8 |
| llm_20261127_0042 | 01:17:03 | normal | 5 (5) | 3 | 0.09 | scale 5->3 | STABLE | scale 5->3 ✓ | 2 | 3.1 |
| llm_20261127_0042 | 01:22:57 | normal | 3 (3) | 2 | 0.08 | scale 3->2 | STABLE | scale 3->2 ✓ | 2 | 2.9 |
| llm_20261127_0042 | 01:28:31 | normal | 2 (2) | 1 | 0.09 | scale 2->1 | STABLE | scale 2->1 ✓ | 2 | 3.3 |
| llm_20261127_0139 | 01:48:59 | normal | 1 (1) | 2 | 0.28 | scale 1->2 | STABLE | scale 1->2 ✓ | 2 | 2.1 |
| llm_20261127_0139 | 01:54:48 | normal | 2 (2) | 3 | 0.41 | scale 2->3 | STABLE | scale 2->3 ✓ | 2 | 2.3 |
| llm_20261127_0139 | 02:00:35 | normal | 3 (3) | 4 | 0.27 | scale 3->4 | STABLE | scale 3->4 ✓ | 2 | 4.5 |
| llm_20261127_0139 | 02:06:43 | normal | 4 (4) | 5 | 0.25 | scale 4->5 | STABLE | scale 4->5 ✓ | 2 | 17.4 |
| llm_20261127_0139 | 02:13:42 | normal | 5 (5) | 3 | 0.08 | scale 5->3 | STABLE | scale 5->3 ✓ | 2 | 5.3 |
| llm_20261127_0139 | 02:19:38 | normal | 3 (3) | 2 | 0.09 | scale 3->2 | STABLE | scale 3->2 ✓ | 2 | 2.8 |
| llm_20261127_0139 | 02:25:02 | normal | 2 (2) | 1 | 0.09 | scale 2->1 | STABLE | scale 2->1 ✓ | 2 | 2.0 |
| llm_20261127_0326 | 03:36:37 | normal | 1 (1) | 2 | 0.30 | scale 1->2 | STABLE | scale 1->2 ✓ | 2 | 5.3 |
| llm_20261127_0326 | 03:42:34 | normal | 2 (2) | 3 | 0.31 | scale 2->3 | STABLE | scale 2->3 ✓ | 2 | 1.9 |
| llm_20261127_0326 | 03:48:23 | normal | 3 (3) | 4 | 0.29 | scale 3->4 | STABLE | scale 3->4 ✓ | 2 | 31.0 |
| llm_20261127_0326 | 03:54:25 | normal | 4 (4) | 5 | 0.30 | scale 4->5 | STABLE | scale 4->5 ✓ | 2 | 5.7 |
| llm_20261127_0326 | 04:01:18 | normal | 5 (5) | 3 | 0.10 | scale 5->3 | STABLE | scale 5->3 ✓ | 2 | 55.4 |
| llm_20261127_0326 | 04:07:24 | normal | 3 (3) | 2 | 0.09 | scale 3->2 | STABLE | scale 3->2 ✓ | 2 | 2.5 |
| llm_20261127_0326 | 04:12:38 | normal | 2 (2) | 1 | 0.09 | scale 2->1 | STABLE | scale 2->1 ✓ | 2 | 12.5 |
| stuck_llm_20261123_0435 | 04:42:06 | stuck | 1 (0) | 1 | 4.59 | restart | STABLE | LLM | 4 | 9.1 |
| stuck_llm_20261126_1149 | 11:56:27 | stuck | 1 (0) | 1 | 4.60 | restart | STABLE | LLM | 4 | 34.2 |
| stuck_llm_20261126_1643 | 16:50:14 | stuck | 1 (0) | 1 | 4.61 | restart | STABLE | LLM | 4 | 4.9 |
| stuck_llm_20261126_2036 | 20:43:33 | stuck | 1 (0) | 1 | 4.60 | restart | STABLE | LLM | 5 | 70.5 |
| stuck_llm_20261126_2358 | 00:05:10 | stuck | 1 (0) | 1 | 4.60 | restart | STABLE | LLM | 4 | 16.3 |

## The 4 invalid runs (battery; 18:42 also a host slowdown)

- Wake-ups: 20; the rule fires at **14**, the same action as the LLM at **14/14**.
- LLM calls: 54 in all; the rule would save **34** (63%), and 339 s of agent time (median 2.6 s per wake-up, max 122.1 s).
- To the LLM: 6 wake-ups: minimum = current 4, re-wake 2.

| Run | At | Scenario | Pods (ready) | Minimum | p95 | LLM did | Verdict | Rule | Calls | Agent s |
|---|---|---|---|---|---|---|---|---|---|---|
| llm_20261126_1527 | 15:37:27 | normal | 1 (1) | 2 | 0.22 | scale 1->2 | STABLE | scale 1->2 ✓ | 2 | 2.6 |
| llm_20261126_1527 | 15:43:19 | normal | 2 (2) | 3 | 0.26 | scale 2->3 | STABLE | scale 2->3 ✓ | 2 | 2.2 |
| llm_20261126_1527 | 15:49:09 | normal | 3 (3) | 4 | 0.31 | scale 3->4 | STABLE | scale 3->4 ✓ | 2 | 2.3 |
| llm_20261126_1527 | 15:55:41 | normal | 4 (4) | 5 | 0.25 | scale 4->5 | STABLE | scale 4->5 ✓ | 2 | 2.0 |
| llm_20261126_1527 | 16:02:21 | normal | 5 (5) | 3 | 0.08 | scale 5->3 | STABLE | scale 5->3 ✓ | 5 | 122.1 |
| llm_20261126_1527 | 16:08:24 | normal | 3 (3) | 2 | 0.09 | scale 3->2 | STABLE | scale 3->2 ✓ | 4 | 104.5 |
| llm_20261126_1527 | 16:13:39 | normal | 2 (2) | 1 | 0.09 | scale 2->1 | STABLE | scale 2->1 ✓ | 2 | 5.3 |
| llm_20261126_1842 | 18:52:39 | normal | 1 (1) | 2 | 0.28 | scale 1->2 | STABLE | scale 1->2 ✓ | 2 | 2.4 |
| llm_20261126_1842 | 18:55:11 | normal | 2 (2) | 2 | 0.31 | no action | - | LLM | 2 | 45.2 |
| llm_20261126_1842 | 18:58:27 | normal | 2 (2) | 3 | 0.23 | scale 2->3 | STABLE | scale 2->3 ✓ | 2 | 2.3 |
| llm_20261126_1842 | 19:02:07 | normal | 3 (3) | 3 | 2.35 | no action | - | LLM | 4 | 26.0 |
| llm_20261126_1842 | 19:03:33 | normal | 3 (3) | 4 | 0.46 | scale 3->4 | STABLE | scale 3->4 ✓ | 2 | 50.0 |
| llm_20261126_1842 | 19:05:50 | normal | 4 (4) | 4 | 0.35 | no action | - | LLM | 4 | 76.5 |
| llm_20261126_1842 | 19:09:27 | normal | 4 (4) | 5 | 0.49 | scale 4->5 | UNSTABLE | scale 4->5 ✓ | 3 | 33.2 |
| llm_20261126_1842 | 19:11:04 | normal | 5 (5) | 5 | 1.49 | restart | UNSTABLE | LLM (re-wake) | 5 | 117.7 |
| llm_20261126_1842 | 19:16:23 | normal | 5 (5) | 4 | 10.00 | no action | - | LLM (re-wake) | 3 | 4.1 |
| llm_20261126_1842 | 19:17:27 | normal | 5 (5) | 3 | 0.19 | scale 5->3 | STABLE | scale 5->3 ✓ | 2 | 2.2 |
| llm_20261126_1842 | 19:19:10 | normal | 3 (3) | 3 | 0.31 | no action | - | LLM | 2 | 2.8 |
| llm_20261126_1842 | 19:23:24 | normal | 3 (3) | 2 | 0.09 | scale 3->2 | STABLE | scale 3->2 ✓ | 2 | 2.6 |
| llm_20261126_1842 | 19:28:38 | normal | 2 (2) | 1 | 0.10 | scale 2->1 | STABLE | scale 2->1 ✓ | 2 | 5.4 |

