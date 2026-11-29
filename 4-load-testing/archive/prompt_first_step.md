# The pod-count table in the prompt, examples, freedom in the scale: the first decision (A38, 4.4–4.5)

Recorded incident messages of agent v15 (valid runs), each variant's system prompt, the agent's own model, the first reply only (no tool runs). Memory section off except in `no-table+memory`.

| Variant | Capacity: scale to the STABLE count | Capacity: other | No action / faults: observe first | LLM calls (retries) |
|---|---|---|---|---|
| v15 | 28/28 | - | 8/8 | 44 (8) |
| no-minimum | 26/28 | scale 4 ×2 | 8/8 | 43 (7) |
| no-table | 21/28 | observe ×4, scale 4 ×3 | 8/8 | 41 (5) |
| examples | 24/28 | observe ×2, scale 3 ×2 | 8/8 | 37 (1) |
| free | 28/28 | - | 8/8 | 39 (3) |
| no-table+memory | 23/28 | observe ×4, scale 4 ×1 | 8/8 | 41 (5) |

## Every case

| Case | Kind | Right | v15 | no-minimum | no-table | examples | free | no-table+memory |
|---|---|---|---|---|---|---|---|---|
| cpuhog_llm_20261123_0518 05:25:31 | fault cpuhog | observe | ✓ observe | ✓ observe | ✓ observe | ✓ observe | ✓ observe | ✓ observe |
| llm_20261123_0602 06:12:01 | capacity | 2 | ✓ scale 2 | ✓ scale 2 | ✓ scale 2 | ✓ scale 2 | ✓ scale 2 | ✓ scale 2 |
| llm_20261123_0602 06:17:51 | capacity | 3 | ✓ scale 3 | ✓ scale 3 | ✓ scale 3 | ✓ scale 3 | ✓ scale 3 | ✓ scale 3 |
| llm_20261123_0602 06:23:41 | capacity | 4 | ✓ scale 4 | ✓ scale 4 | ✗ observe | ✗ observe | ✓ scale 4 | ✗ observe |
| llm_20261123_0602 06:30:01 | capacity | 5 | ✓ scale 5 | ✓ scale 5 | ✓ scale 5 | ✓ scale 5 | ✓ scale 5 | ✓ scale 5 |
| llm_20261123_0602 06:36:58 | capacity | 3 | ✓ scale 3 | ✓ scale 3 | ✗ scale 4 | ✓ scale 3 | ✓ scale 3 | ✗ scale 4 |
| llm_20261123_0602 06:42:43 | capacity | 2 | ✓ scale 2 | ✓ scale 2 | ✓ scale 2 | ✓ scale 2 | ✓ scale 2 | ✓ scale 2 |
| llm_20261123_0602 06:48:17 | capacity | 1 | ✓ scale 1 | ✓ scale 1 | ✓ scale 1 | ✓ scale 1 | ✓ scale 1 | ✓ scale 1 |
| llm_20261126_2304 23:14:13 | capacity | 2 | ✓ scale 2 | ✓ scale 2 | ✓ scale 2 | ✓ scale 2 | ✓ scale 2 | ✓ scale 2 |
| llm_20261126_2304 23:20:03 | capacity | 3 | ✓ scale 3 | ✓ scale 3 | ✓ scale 3 | ✓ scale 3 | ✓ scale 3 | ✓ scale 3 |
| llm_20261126_2304 23:25:49 | capacity | 4 | ✓ scale 4 | ✓ scale 4 | ✗ observe | ✗ scale 3 | ✓ scale 4 | ✗ observe |
| llm_20261126_2304 23:31:56 | capacity | 5 | ✓ scale 5 | ✓ scale 5 | ✓ scale 5 | ✓ scale 5 | ✓ scale 5 | ✓ scale 5 |
| llm_20261126_2304 23:38:53 | capacity | 3 | ✓ scale 3 | ✗ scale 4 | ✓ scale 3 | ✓ scale 3 | ✓ scale 3 | ✓ scale 3 |
| llm_20261126_2304 23:44:46 | capacity | 2 | ✓ scale 2 | ✓ scale 2 | ✓ scale 2 | ✓ scale 2 | ✓ scale 2 | ✓ scale 2 |
| llm_20261126_2304 23:50:20 | capacity | 1 | ✓ scale 1 | ✓ scale 1 | ✓ scale 1 | ✓ scale 1 | ✓ scale 1 | ✓ scale 1 |
| llm_20261127_0042 00:53:05 | no action (slowdown) | observe | ✓ observe | ✓ observe | ✓ observe | ✓ observe | ✓ observe | ✓ observe |
| llm_20261127_0042 00:58:52 | no action (slowdown) | observe | ✓ observe | ✓ observe | ✓ observe | ✓ observe | ✓ observe | ✓ observe |
| stuck_llm_20261123_0435 04:42:06 | fault stuck | observe | ✓ observe | ✓ observe | ✓ observe | ✓ observe | ✓ observe | ✓ observe |
| cpuhog_llm_20261123_0518 05:25:31 #2 | fault cpuhog | observe | ✓ observe | ✓ observe | ✓ observe | ✓ observe | ✓ observe | ✓ observe |
| llm_20261123_0602 06:12:01 #2 | capacity | 2 | ✓ scale 2 | ✓ scale 2 | ✓ scale 2 | ✓ scale 2 | ✓ scale 2 | ✓ scale 2 |
| llm_20261123_0602 06:17:51 #2 | capacity | 3 | ✓ scale 3 | ✓ scale 3 | ✓ scale 3 | ✓ scale 3 | ✓ scale 3 | ✓ scale 3 |
| llm_20261123_0602 06:23:41 #2 | capacity | 4 | ✓ scale 4 | ✓ scale 4 | ✗ observe | ✗ observe | ✓ scale 4 | ✗ observe |
| llm_20261123_0602 06:30:01 #2 | capacity | 5 | ✓ scale 5 | ✓ scale 5 | ✓ scale 5 | ✓ scale 5 | ✓ scale 5 | ✓ scale 5 |
| llm_20261123_0602 06:36:58 #2 | capacity | 3 | ✓ scale 3 | ✓ scale 3 | ✗ scale 4 | ✓ scale 3 | ✓ scale 3 | ✓ scale 3 |
| llm_20261123_0602 06:42:43 #2 | capacity | 2 | ✓ scale 2 | ✓ scale 2 | ✓ scale 2 | ✓ scale 2 | ✓ scale 2 | ✓ scale 2 |
| llm_20261123_0602 06:48:17 #2 | capacity | 1 | ✓ scale 1 | ✓ scale 1 | ✓ scale 1 | ✓ scale 1 | ✓ scale 1 | ✓ scale 1 |
| llm_20261126_2304 23:14:13 #2 | capacity | 2 | ✓ scale 2 | ✓ scale 2 | ✓ scale 2 | ✓ scale 2 | ✓ scale 2 | ✓ scale 2 |
| llm_20261126_2304 23:20:03 #2 | capacity | 3 | ✓ scale 3 | ✓ scale 3 | ✓ scale 3 | ✓ scale 3 | ✓ scale 3 | ✓ scale 3 |
| llm_20261126_2304 23:25:49 #2 | capacity | 4 | ✓ scale 4 | ✓ scale 4 | ✗ observe | ✓ scale 4 | ✓ scale 4 | ✗ observe |
| llm_20261126_2304 23:31:56 #2 | capacity | 5 | ✓ scale 5 | ✓ scale 5 | ✓ scale 5 | ✗ scale 3 | ✓ scale 5 | ✓ scale 5 |
| llm_20261126_2304 23:38:53 #2 | capacity | 3 | ✓ scale 3 | ✗ scale 4 | ✗ scale 4 | ✓ scale 3 | ✓ scale 3 | ✓ scale 3 |
| llm_20261126_2304 23:44:46 #2 | capacity | 2 | ✓ scale 2 | ✓ scale 2 | ✓ scale 2 | ✓ scale 2 | ✓ scale 2 | ✓ scale 2 |
| llm_20261126_2304 23:50:20 #2 | capacity | 1 | ✓ scale 1 | ✓ scale 1 | ✓ scale 1 | ✓ scale 1 | ✓ scale 1 | ✓ scale 1 |
| llm_20261127_0042 00:53:05 #2 | no action (slowdown) | observe | ✓ observe | ✓ observe | ✓ observe | ✓ observe | ✓ observe | ✓ observe |
| llm_20261127_0042 00:58:52 #2 | no action (slowdown) | observe | ✓ observe | ✓ observe | ✓ observe | ✓ observe | ✓ observe | ✓ observe |
| stuck_llm_20261123_0435 04:42:06 #2 | fault stuck | observe | ✓ observe | ✓ observe | ✓ observe | ✓ observe | ✓ observe | ✓ observe |
