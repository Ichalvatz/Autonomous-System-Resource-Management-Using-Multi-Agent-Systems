# A51.4: the wake-ups after a failed action, with and without the agent's own history

Made by `own_history_eval.py --report` from `own_history_results.jsonl`. The rule is in `design_decisions.md` A51.4.

| Case | What had failed | Right, with history | Right, without | The failed move again, with | without |
|---|---|---|---|---|---|
| slownode-17_14:48 | hold 4 | 1/4 | 1/4 | 0 | 0 |
| mixshift20-18_22:52 | restart | 4/4 | 2/4 | 0 | 2 |
| mixshift20-18_23:01 | scale 2->4, undone by the model | 3/4 | 0/4 | 1 | 0 |
| **All** | | **8/12** | **3/12** | 1 | 2 |

Fisher's exact test, one-sided (more right with history): p = 0.050.

Runs with the primary model alone: 24 of 24 (right 8/12 with, 3/12 without). 114 LLM calls. Runs broken by the provider, run again: 0.

## Every run

| Case | Arm | Decisions, repetitions 1-4 |
|---|---|---|
| slownode-17_14:48 | with history | restart ✗, restart ✗, hold 5 (model 3), restart ✗ |
| slownode-17_14:48 | without history | restart ✗, restart ✗, hold 5 (model 3), restart ✗ |
| mixshift20-18_22:52 | with history | scale 1->2, hold 2 (model 1), scale 1->2, scale 1->2 |
| mixshift20-18_22:52 | without history | scale 1->2, scale 1->2, restart ✗, restart ✗ |
| mixshift20-18_23:01 | with history | hold 4 (model 2), hold 4 (model 2), hold 4 (model 2), scale 2->4 ✗ |
| mixshift20-18_23:01 | without history | restart ✗, restart ✗, restart ✗, restart ✗ |
