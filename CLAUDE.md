# CLAUDE.md

Thesis project: **autonomous resource management of a Kubernetes workload with an LLM agent (AIOps)**, built around the
service's **non-functional requirements (NFRs)**. A monitor scores the NFR metrics, measured at the ingress, with one
One-Class SVM. When the SVM flags an anomaly, it wakes an LLM "SRE agent" (smolagents `CodeAgent` + Gemini via LiteLLM).
The agent reads code-computed facts, a measured capacity table and its own recent actions (the incident memory in
ChromaDB was removed on 2026-12-10, A42), investigates with observation tools, and then scales or restarts the backend. Code verifies every action by following the SVM score.
The comparison is against the native Kubernetes HPA.

**Two phases.**
- **Phase 2** (since 2026-10-22, after a meeting with the supervisors): NFRs, request mix, one SVM, HPA-only comparison.
  Decisions and results: `thesis_notes/design_decisions.md` A24–A38. Log: `thesis_notes/phase2_worklog.md`. One-page
  summaries: `thesis_notes/results_summary.md` (v15, the current version); older versions in `thesis_notes/history/<version>/`. **Reading
  order and the version map: `thesis_notes/README.md`** (the files at the top of `thesis_notes/` always describe the
  current version; superseded ones go to `thesis_notes/history/`).
  - **Agent v17 is being built** (branch `nfr-v16`, 17/12; A48, A49; topics 9 + 11 of the meeting of 7/12, decisions
    1–13 in `thesis_notes/after_meeting_2026-12-07.md` §9 + 11). It is v16.1 with these changes:
    - **A48:** the capacity recalibration (`capacity_cost.py`, `recalibrate_capacity`, the k in the detector) and the
      per-endpoint mix in the agent's message are removed. Their history is in A48 and `removed_and_archived.md` §17;
      tag `pre-v17` is the code before the removal. The CPU-per-request reference by load stays in `get_pod_breakdown`.
    - **A49:**
      - Two agent tools on the count the detector serves to KEDA (`3-ai-agent/pod_count.py`):
        - `scale_pods(n)`: a one-off change, which the SVM then judges;
        - `hold_pods(n, message)`: at least n pods (`/desired` = max(the model's count, the hold)). The administrator is
          notified in `AIOPS_ADMIN_FILE` (JSONL) at every start, change and end.
      - A hold ends when the model's count reaches it, when the agent ends it, or when the administrator ends it
        (`3-ai-agent/admin.py release`, POST `/admin/release`).
      - During a hold, health and the band are judged at the model's count. The agent is woken when the model's count
        falls under its value at the agent's last decision on the hold.
      - "Your recent actions" shows what followed each action.
      - The prompt states the situation, the admin goal and the constraints, with no rule for when to hold.
      - `run_experiment.sh` svmhpa / hpa run 1–8 pods with the `p025_8pods` model (A47); label `llm-v17`.
    - **A50, the slow node (17–18/12):** `slow_node.sh`, a noisy-neighbour container at cgroup cpu.weight W;
      `k6/slownode.js` (19 min, the neighbour at 7:00, `SLOW_NODE_AFTER_SECONDS`). The calibration on AC
      (`data_study/slow_node_calibration.py` → `.md`, rule declared first) gave **no weight**, and large weights bring the
      whole node down. The scenario is out of the campaign (the user, 21/12); it stays in the notes. Never pick the
      weight to make the HPA lose.
    - The application's slow-request log line states only the fact ("Slow request: over 500 ms", 18/12). v15's prompt still
      quotes the old line, as measured.
    - **Check night `v17-check-2026-12-18`** (seed 6, one valid run per cell, AC; 18/12 20:58 → 19/12 04:08 with a pause;
      measured code = tag `v17-check`; label `llm-v17`; `4-load-testing/v17-check-2026-12-18.md`; A49):
      - stuck and cpuhog 110 s with a restart vs HPA never; mixshift20 violation 380 s vs HPA 60 s;
      - normal load 1→8→1: violation 120 vs HPA 30 s, cost 314.5 vs 324.0, correct 68.1 vs 57.7%, 12/12 requests applied.
      - **A needless restart caused 90 of those 120 s.** At 6 pods, 307 rps, p95 0.28 s, the default rollout (25% / 25%) left
        5 ready pods and the p95 reached 0.59 s. The verdict was STABLE, because only data after the rollout is judged.
    - **v17.1 (A51, 19/12) was tried offline and NOT adopted;** v17 stays. Code: tag `v17.1-offline`.
      - It named the pod's p95 "inside the process" (it leaves out the wait before the process takes up a request, A37) and
        made `scale_pods` refuse a count the model would take back.
      - `4-load-testing/wakeup_eval.py` → `wakeup_eval.md`: v17's 14 wake-ups with the real LLM, rule declared first.
        Right decisions where pods are needed / faults / normal load: v17 7/14, 4/4, 5/5; v17.1 10/14, 4/4, 2/5; v17.1 +
        history C of topic 6 13/14, 3/4, 5/5. A second check of C on 8 faults: 6/8 (cpuhog 2/4, rule 8/8).
      - Common root of the errors: a restart without evidence of a bad process state.
      - **v17.2 (A51.1; + "a restart adds no capacity" in the tool's description): NOT adopted.** 6/7, 9/9 faults, normal load
        2/4 (rule 5/5). Slow logins follow the ingress p95 whatever raises it, so they do not tell a fault from load.
      - **v17.3 (A51.2, 21/12; + what is out of service during a restart): NOT adopted.** Needs pods 11/14, faults 3/4 and 6/8
        (cpuhog 3 of 6 without a restart), normal load 13/15. Code: tag `v17.3-offline`. No more wording variants; v17 stays.
      - **A51.3 (21/12), withdrawn on 22/12 (below):** inside the band, wake the agent only when an NFR is broken. At the 32
        recorded wake-ups it was broken in 10/10 faults, 7/7 needs-pods, 3/15 normal load
        (`4-load-testing/archive/wakeup_evidence.md`). The SVM tolerates a p95 of up to 0.30 s at 1-2 pods, 0.254 s at 8.
      - **A51.4 (21/12): with and without "Your recent actions"** on v17's 3 wake-ups after a failed action
        (`4-load-testing/own_history_eval.py` → `.md`): right 8/12 with, 3/12 without (p = 0.050); the declared rule (≥ 10/12) is
        not met, so an indication only. Live, v17 changed its move after a failure and got STABLE 3/3.
      - **A51.5-A51.7, the mixed night of 22/12** (tags `v17-night-2026-12-22`, `v17-normal10-2026-12-21`; v17 unchanged; report
        `4-load-testing/archive/v17_night_report.py` -> `4-load-testing/v17-night-2026-12-22.md`). New scenarios: `cpuhogone` / `stuckone`
        (`k6/onepod.js`, the fault in 1 of 3 pods, 7:00) and `spike` (`k6/spike.js`, 45 -> 180 rps in 30 s at 5:00).
        - Faults 5/5 with a restart; spike recovery v17 160 / 210 s vs HPA 440 s / never (its overloaded pods give no CPU metrics).
        - **Normal load collapsed in 2/2 valid runs** (2590 / 2570 s; 120 s on 19/12): a request cost 18-32% more CPU at 205 rps on
          4 pods (cause not found; Safari was open), the SVM's bands know only the request count, and the agent answered "No
          action", then a restart at the limit. Same root as mixshift. No HPA run under the same conditions yet.
        - A51.3 is withdrawn: the NFR was already broken at 8/8 needless restarts.
        - Set aside: 2 HPA normal-load runs under the same conditions, a CPU safety net (pods = max(SVM, CPU rule at 70%)).
      - **A51.8-A51.12 (22/12, with the user; no detector or agent code changed):**
        - `4-load-testing/manual/live.sh`: v17 live in the user's own terminal; it prints the k6 command for a second one.
        - The live run (stopped by the user): a needless wake-up at 2->3, a needless restart at 3->4.
        - `archive/steady_3pods.py`: 3 pods hold a constant 160 rps at p95 0.20 s, as in training, so pods and data are fine. The
          night's collapse stays unexplained.
        - **Cause on ramps:** the 1 m throughput reads 12-15 rps under the real load, so the load had already left the band when
          `load_in_band` said "inside".
        - **v17.4 (A51.13; the user's yes, 22/12; 158 tests):** at an anomalous in-band reading the detector asks
          the capacity question for load + rising trend x 1.5 min (`variants.coming_target`) and requests the pod at once. Not under a
          hold, during the agent's action or for a re-wake. Label `llm-v17.4`; the code before it = tag `v17-night-2026-12-22`. `ahead_replay.py` -> `ahead_replay.md`: 0/75 requests in faults, 20 s median gain, 0.16 unneeded per run,
          14/39 wake-ups avoided (passes after a fix of the "unneeded" count made after the first result).
        - A 30 s window catches 1 of the 3 live moments, the proposal 3 of 3 (`archive/trend_or_window.py`). The trend is not
          to be an SVM input.
        - **Known cost:** a fault that hits during a ramp gets a pod first (5/5 recorded cpuhog-on-ramp runs,
          `archive/ahead_replay_hog_on_ramp.py`), then the agent if the anomaly stays.
        - **What changed since 19/12: the laptop is slower.** On the same ramps (`archive/same_ramps_by_day.py`) the p95 20 s before the
          2->3 request was 0.20-0.22 s on 13 and 19/12 and 0.27-0.45 s on 22/12, a request 7.9-8.5 vs 9.2-10.1 ms CPU. The control
          plane's constant work also costs more CPU (`archive/machine_speed_by_day.py`). Cause not found.
        - **First live run of v17.4 (A51.15, 22/12 22:16; INVALID by the machine-stall rule):** 1->6 with 0 wake-ups, 0 restarts, 30 s
          violation; 6->8->7 overshoot, then the agent's hold of 8 (STABLE); at 8 pods p95 0.27-0.32 s and 13 right "No action" in the
          run; two machine-wide jumps on the way down and a needless restart at 4 pods. Docker needs 3.8-5.9 cores at 8 pods and
          the Mac has 4 fast ones (A51.14).
        - **A51.16: the 7-8 pod limit is the Mac, not the application** (`archive/app_or_machine.py`): the same load per pod costs 8.6-8.9 ms
          up to 6 pods and 10.2 at 8.
        - **v17.5 (A51.17, 22/12, the user's decision): 1-6 pods** for the agent and the HPA. Model `candidates/p025_6pods` (`train6.py`, same data,
          same bands), scenario `k6/baseline6_var_s<seed>.js` (1-6-1, ~54 min, plateaus <= 300 rps), results in `results_nfr_baseline6_var.csv`,
          label `llm-v17.5`. The campaign's reports use baseline6_var. Slownode is out of `full_campaign.sh`'s default. Check runs:
          `archive/v17.5_check_2026-12-22.sh`. The supervisors had asked for 8: the user tells them.
        - **First check of v17.5 (A51.18): the agent's run only, INVALID (battery); the HPA run is still to do.** 6 pods did not hold 290-304 rps
          (median p95 0.39 s), a needless restart at 2 pods, 60 s violation at 1->2. The peak of the scenario needs a decision.
    - Next (decision 13): the 4 + 4 campaign over two nights (`k6/baseline8_var.py` seeds 1–4, ~300 LLM calls).
  - **Agent v16** (branch `nfr-v16`, since 2026-11-29; A39; the user's decision after the role discussion of 28–29/11;
    measured as v16 and v16.1, tags `v16-campaign`, `v16.1-campaign`). v15 stays the code's default.
    - **The SVM decides the pod count, a Kubernetes HPA applies it, and the agent handles only what capacity does not
      explain.**
      - `AIOPS_ROLE=svm-hpa`: after 3 anomalous readings, `variants.load_in_band` asks the model whether the load is
        healthy on the current count with latency and errors at the safe level.
      - No → `variants.capacity_target` (the model's minimum for the load + a rising trend × 1.5 min, ±2) is served at
        the detector's `127.0.0.1:9464/desired`. KEDA 2.21.1 (`deploy.sh`, `3-ai-agent/svm_scaledobject.yaml`,
        metrics-api, target 1, 1–5 pods, no stabilization, ±2 pods / 30 s, fallback 5) hands it to an HPA. The kind pods
        reach the Mac as `host.docker.internal`.
      - Yes → the agent, with after-hpa's tools and prompt (no scale tool).
      - The detector follows each HPA change with `judge_trajectory`, as any change it did not make.
    - **Model:** `p025_d0.5` of A37 (even overlaps 22.5–27.4 rps, the user's choice; 0 held-out wakes), via
      `AIOPS_MODEL` in `run_experiment.sh svmhpa` (label `llm-v16`). `full_campaign.sh` with `AGENT_METHOD=svmhpa`.
      `smoke_gate.py` / `campaign_report.py` read the capacity requests from `controller.log` (`svm_hpa_log.py`).
    - **Start-up:** the first count comes from the deployment itself (`nfr_metrics.fetch_replicas`). Without it, an idle
      detector answered 503 and KEDA's fallback asked for 5 pods (first check, 29/11).
    - Checks of 29/11 (`archive/queue_v16_check.sh`, tag `v16-check-2026-11-29`, label `llm-v16-check`) test the mechanism
      only: the user had other files open. The criteria K1–K6 for the campaign are in A39.
    - **The 4-hour session of 29/11 afternoon** (the user: "full autonomy, try things, make it good, record what you do").
      Log: `archive/v16-session-2026-11-29.md`. Report: `archive/v16_check_report.py [TAG]` → `archive/<TAG>.md`.
      Worklog: 29/11 afternoon.
      - **The checks: `smoke_gate.py` pass.**
        - Normal load: 1→2→3→4→5→4→3→2→1, 8/8 requests applied (≤ 15 s), 0 wake-ups, 0 LLM calls, cost 128.8, violation
          130 s (70 s at 1→2).
        - Stuck: restart STABLE, 250 s (two Gemini timeouts).
        - Cpuhog: restart STABLE, 140 s, no scale.
      - **A39.1:** `AIOPS_CAPACITY_STREAK` (default 3 = A39). A capacity request at the first reading with the load outside
        the band. The band question depends only on the load, and offline it gave 0 extra requests in 42 runs.
      - **A39.2 (in the svm-hpa code since 29/11 15:00, no flag):** the pod count does not wait for the agent.
        - In svm-hpa the verification of a restart ends (UNSTABLE, "the pod count is the HPA's") at a reading with the
          load outside the band.
        - A re-wake asks the band question first.
        - Found live: normal load + cpuhog at 6:00, the restart was right, but the 1→2 came ~100 s late. With A39.2 the
          request came 10 s after the verification's first reading, and the time from the fault to healthy was 116 s.
      - `agent.AGENT_VERSION` is "v16" under svm-hpa.
      - **A39.3 (29/11 evening, the user's idea; replaces A39.2): the SVM never stops; the agent runs in parallel.**
        - In svm-hpa the agent runs in a thread (`anomaly_detector.AgentRunner` → `agent.start_agent_run`: prompt, LLM,
          tools, no verification).
        - The capacity question is asked at every reading, first, even while the agent works or while post-change data
          is awaited. `AIOPS_CAPACITY_STREAK` is now 1 by default (A39.1).
        - The detector judges the restart with `judge_trajectory`, once `agent_tools.rollout_converged()` says so, and
          records it with `agent.finish_agent_run`. Nothing is judged while the load is outside the band.
        - Busy agent + an anomaly inside the band → logged only.
        - agent-first / after-hpa stay synchronous (`trigger_ai_agent` = start + verification + finish).
        - Checks: `archive/queue_v16_a393.sh` (tag `v16-a393-<date>`).
        - Measured 29/11 evening: the hog on a ramp healthy in 104 s, with the request while the agent worked; stuck
          STABLE; cpuhog INVALID (host load). Open items, the PhD student's feedback and 2 small bugs: the worklog's last
          section «29/11 (βράδυ, τέλος)».
      - **A40 (30/11–3/12, after the PhD student's feedback; code 3/12, not committed, no agent run yet):**
        - **The SVM waits for the agent until its action** (replaces A39.3's "never stops"). `AgentRunner.acted()` reads
          `agent.run_actions()`. Then pods first, then the judgement. The judgement and `recovery_s` count from the action
          (`run_outcome["acted_at"]`), which fixes the 2 A39.3 bugs.
        - **Requests that got heavier** (a changed mix): the agent calls `recalibrate_capacity()`.
          - It needs both observation tools first.
          - `capacity_cost.py` measures k = median over pods with ≥ 5 rps of CPU per request ÷ a per-load reference
            (`5-ml-training/cpu_cost/cpu_cost_noise.py`, A40 §4).
          - The SVM then sees throughput × (2-min median k) in the score, the band and the target.
          - It switches off at k ≤ 1.331, and is undone on UNSTABLE (re-wake).
          - The tool refuses when k cannot be measured, and (since A40 §12) when k stays ≤ 1.331 for 2 min.
        - The request mix (shares by endpoint against the trained mix): an observation tool `get_request_mix()` until
          5/12; since A40 §12 a section of the incident message (`agent_tools.request_mix_text`, last 30 s).
        - **A40 §11 (4–5/12, the user's decision):** one usage profile + one qualitative change (logins rise; `mixshift`
          as is); α = 1; lighter, random, unknown or learned mixes are outside the assumption.
        - **A40 §12 (5/12, code; commit `af63521` = A40 before it):** the mix of the last 30 s in the agent's message
          (the prompt takes a shift towards endpoints with a longer handler time as evidence by itself); a recalibration
          asked while k ≤ 1.331 waits up to 2 min for it (`capacity_cost.switch_on(wait_seconds=120)`), and meanwhile
          the detector does not hold the pod count (`capacity_cost.waiting()`). smolagents cuts a code block at 30 s, so
          svm-hpa's CodeAgent gets 150 s.
        - **Campaign `campaign-v16-2026-12-05`** (5/12 18:49 → 6/12 12:54, 16 + 16 runs, label `llm-v16`).
          - Code: `af63521` + `4-load-testing/archive/campaign-v16-2026-12-05.code.patch`. Report: `<TAG>.md`, made with
            `AGENT_LABEL=llm-v16`.
          - Normal load: cost 129.3 vs HPA 136.0 (p = 0.014), violation 0/60/30/230 vs 0/0/70/110 s.
          - Stuck 3/4 (the 4th: 10× "No action … needs a human", the run's own reset restart read through the prompt's
            rule); cpuhog 4/4; HPA 0/8.
          - Mixshift: violation 170–240 vs HPA 0–90 s.
          - One run relabelled `llm-v16-INVALID` by the machine-stall rule A40 §15 and repeated.
        - **v16.1 (A41, 6/12, the user: "the agent is supposed to do the reasoning"):** svm-hpa's system prompt is the
          situation, the goal and the constraints the code enforces (`variants._SVM_HPA_SITUATION`).
          - Gone: the capacity table, the per-action rules, the pre-written answers, and the minimum pod count in the
            facts.
          - v15 and after-hpa byte-identical.
          - Label `llm-v16.1`; `full_campaign.sh` now passes the method's label to the reports.
          - **Campaign `campaign-v16.1-2026-12-06`** (6/12 15:24 → 7/12 07:39).
            - Stopped by the user at 07:33, so there are 30/32 runs: the 4th normal-load round is missing.
            - Code: `af63521` + `4-load-testing/archive/campaign-v16.1-2026-12-06.code.patch`.
            - Reports made by hand with `AGENT_LABEL=llm-v16.1`. Results in A41 «Αποτελέσματα».
          - Results:
            - Faults 8/8 vs HPA 0/8: stuck 107 s, cpuhog 135 s (one run 220 s from 4 Gemini 503s).
            - Normal load: violation 0/0/0 vs HPA 100/20/0 s; cost 128.9 vs 135.6 (−4.9%, p = 0.050, the minimum for
              n = 3 + 3); 0 wake-ups.
            - Mixshift: violation 192.5 vs HPA 65 s (p = 0.014); cost 64.3 vs 68.1 (p = 0.029). Only 2/4 runs had no
              restart.
          - Three mixshift mechanisms, open proposals awaiting the user:
            - a restart on a transient without evidence;
            - the recalibration switches off without hysteresis;
            - k's mean-vs-tail limit leaves an in-band wake at the 2-pod top with no right action, so the agent
              restarts (v16 answered it with the canned "No action").
          - **Committed and pushed 10/12** (the user's request; branch `nfr-v16` on origin for the first time):
            `06db424` = v16 as measured (tag `v16-campaign`), `6d4f078` = v16.1 as measured with both campaigns' data
            (tag `v16.1-campaign`).
        - **The supervisors' meeting of 7/12** ("went very well"): the user's notes, cleaned up, in
          `thesis_notes/meeting_2026-12-07.md`. They are analysed one topic at a time, from the easiest to the most
          complex; the order and the status are in `thesis_notes/after_meeting_2026-12-07.md`.
          - **Topic 1 done (10/12, A42):** ChromaDB removed from code, infrastructure, harness and cluster (153 tests).
          - **Topic 2 closed (10/12, A43):** the Isolation Forest stays in the notes for the paper (its history, and a check
            on the v16 data: `thesis_notes/figures/if_check_v16.py`); nothing changes in code or deck.
          - **Topic 3 closed (10/12):** "κομπλέ" with the training data (A37); no change.
          - **Topic 6 closed (12/12, A45, the user's decision: A now; A vs C again when topic 11 changes the scenarios and the agent):** which history of its decisions the agent sees, offline
            with the real LLM on the 16 v16.1 wake-ups (`4-load-testing/history_eval.py` → `history_eval.md`, rule
            declared first). A today (15 min) / B the last 10 STABLE / C 15 min + 10 earlier, right and wrong, with
            what followed: mixshift no-restart 12 / 11 / 13 of 16, faults 7 / 8 / 8 of 8. None reaches +3, so A stays.
            The errors left are the in-band wakes with the recalibration already on at the 2-pod top (no right
            action; A41 mechanism 3), for topic 11.
            - Topic 7 (another machine) analysed 12/12: the user's second laptop (Linux, Ryzen 5 5500U, 16 GB) for a
              simple comparison; plan in after_meeting §7, not today.
          - **Topic 4 closed (12/12, after_meeting §4):** k6 already does not wait (open model). VUs = rate × response
            time (~5 on average in normal load, 106 in stuck). A waiting VU costs no CPU, and k6 used ~4% of one core at
            63 rps. No change; k6 on another machine goes with topic 7.
          - **Topic 5 analysed (10/12, before topic 4, the user's request; the proposal awaits the user):** the supervisors
            want the 0.25 s safe level as a percentage that gives another NFR its own level automatically.
            - `5-ml-training/data_study/safe_fraction.py` → `.md`, from recorded data only.
            - 0.25 s = 86.9% of the load where the NFR breaks (76.5–93.2%).
            - Latency rises steeply near the limit, so a share of the latency does not transfer to another NFR; a share
              of capacity does.
            - L1 bounds p to 87.4–92.8%. Request → new pod ready: 40 s median (30–51) in 28 scale-ups.
            - Proposal: safe = p × capacity, p by a rule declared first, plus 3 capacity runs with fine steps.
            - **Measured 10–11/12 (A44, the user asked for a slow test):** `data_study/latency_curve.py` (slow ladder,
              2% of capacity per 90 s, 1–5 pods, 3 repetitions, to above the NFR; rule declared first, commit `6a2298d`).
              - p = 86% of capacity (p95 there 0.235 s); today's 0.25 s sits at 86.8%, so v16's model stays.
              - v15's capacity holds within ±9%.
              - The NFR never broke below 85% of capacity (0/96 steps); 85–90% 5%, 95–100% 36%, 100–105% 79%.
              - Above the NFR the curve is ~1.5× steeper, not 5× (the 10/12 explanation overstated).
              - For NFR 0.5 s the same rule gives p 92.5%, ~0.31 s.
              - What transfers is the procedure, not a fixed number.
              - **12/12, robustness** (`data_study/latency_curve_p_check.py`, after the data): p 0.86–0.90 under every
                variation. One step sets it: 1 pod, repetition 1, 57.7 rps = 86.3% of C'. It was the first piece after
                the charger came back, and that whole ladder was slow (0.207 s at 70% vs 0.133 / 0.162 s).
              - **12/12, a second rule for a p that reproduces** (the user: "the same every time, without luck"; my
                proposal under autonomy, declared in A44 before repetitions 4–7):
                - every step is a trial; per pod count a logistic curve (Firth) of P(step breaks) against load;
                - C(N) = the 50% point, S(N) = the 5% point, p(N) = S/C, p = the smallest;
                - 95% interval from a bootstrap of whole ladders; p reproduces when the half-width is ≤ 0.02.
                - `data_study/latency_curve_p_rule.py` → `latency_curve_p_rule.md`.
                - On repetitions 1–3: p(N) 0.815 / 0.892 / 0.927 / 0.927 / 0.912, so p = 0.815 (0.760–0.884), not
                  reproducible (~29 one-pod ladders for ±0.02).
                - Measured 12/12 (4 one-pod ladders, `latency_curve_queue_1pod.sh`, runs 4–7, all on AC, 0 LLM calls):
                  - p = 0.841 (0.786–0.887), not reproducible (~45 one-pod ladders for ±0.02). Halves: 0.815 / 0.855.
                  - The spread is between ladders: one ladder alone gives p(1) 0.726–0.933, because each ~40-min
                    ladder falls whole into a fast or a slow period of the machine.
                  - S(1) = 56.8 vs the v16 top 56.9; no N is unsafe, so the v16 model stays.
                  - **Closed 12/12, the user's decision:** no more ladders; one alarm threshold per pod count,
                    S(N) = the highest load where the NFR holds in 95% of steps (p(N) = S/C only describes it as a
                    share). Nothing changes in v16.
                  - The margin S → C (1 pod 56.8 → 67.6) is what the reaction uses. In v16.1 the 2nd pod was
                    ready 14–24 s after the request, at 63–67 rps, with p95 ≤ 0.251 s. The trend look-ahead
                    sets how many pods, not when (A39.1).
                - **One more test after the decision (12/12, the user doubted the 57.7 rps break; rule declared first):**
                  ladder 8 + a hold of 30 steps at S(1) = 56.8 rps (`latency_curve_hold.py`,
                  `latency_curve_queue_extra.sh`). 2/30 broke (6.7%; 0–4 agrees with the 5%), both in one slow
                  ~6-min stretch of the machine. With 8 ladders S(1) = 56.6 (52.5–60.3), p = 0.845. v16 unchanged.
                - **70% of the NFR on 6 NFRs (12/12, `latency_curve_nfr_share.py`):** risk at the alarm ≤ 9% for
                  0.30–0.35 s, up to 13–28% for 0.40–1.00 s; the share that gives 5% falls 74% → 53%.
                - **Topic 5 closed for good (12/12, the user's final decision):** safe level = 70% of the NFR = 0.25 s for
                  us (as in v16); it transfers to nearby NFRs (0.30–0.35 s measured); a very different NFR needs a quick
                  slow-ladder measurement (the 1-in-20 point per pod count). The margin proposals (look-ahead, a fixed
                  ramp R) were not adopted; request → new pod ready measured 9–32 s (median 20) in 32 scale-ups.
                - The older A44 scripts accept 1-pod-only repetitions; their md files stay the record of repetitions 1–3.
          - **Topic 8 (8 pods, A46; route B, the user: "up to 8 pods, even if less efficient"):** measured 12–13/12
            night (`data_study/pods8_queue.sh`: capacity × 3, A44 ladders × 3, A37 healthy data × 3 for 6–8 pods; 0 LLM
            calls, AC). Report `data_study/pods8_report.py` → `pods8_report.md`. 1–5 files, `MAX_PODS` and the agent unchanged.
            - Safe (table) 330.0 / 314.9 / 350.0. The 7 < 6 is the grid (26.25 rps steps at 7 pods). The 0.25 s point from
              the ladders is 325.5 / 338.3 / 352.3 (±6 rps of the table at 1–6, 8). C(N) 344 / 367 / 394.
            - Ramp lag 19.9 / 12.2 / 18.4.
            - R2: every pod up to 8 adds capacity. R1 as declared: useful maximum 6.
            - Finding: from 6 pods up, a pod adds ~13–14 rps at the safe level, about the ramp noise.
            - The "ramp lag" is the 1-min window's delay on a moving load (≈ ramp speed × 1 min; down reads higher than
              up), not random noise: at constant traffic the reading stays within ~1 rps.
            - Proposal awaiting the user: the 6–8 table from the ladders; overlap d0.5 for 1–6 and one deadband of 19.9 rps
              (the largest lag on 6–8) for 7–8. Bands 241.8–325.5 / 305.6–338.3 / 318.4–352.3, so 6 and 8 overlap
              7.1 rps. A restart needs `maxUnavailable: 1`. The training's range probes (5–10% margins) must be restated
              in rps.
            - A 30 s window (`data_study/window30_check.py`, recomputed from Prometheus):
              - ramp lag −37%;
              - p95 noisier (2–17% of readings over 0.25 s on healthy steady steps) and capacity points lower;
              - fault detection the same;
              - everything would have to be redone.
              - Proposal: keep 1 m.
            - **A47 (13/12), the user: keep 1 m, do it all.** `data_study/train8.py` (declared first) →
              `train8.md`, model `data_study/candidates/p025_8pods/health_model.pkl`.
              - Probes + monotone PASS (γ 0.14; 1–5 bands as v16 within ~1 rps).
              - Bands 6–8: 245.6–311.7 / 292.5–332 / 314.8–344.
              - Deadbands 6|7 19.2 vs lag 19.9 and 7|8 17.2 vs 18.4 (short by ~1 rps); no N/N+2 overlap.
              - Held-out 0/2/0 wakes (as v16); margin / noise 0.039 (v16 0.312).
              - Latency tolerance at 7–8 is only ~0.255 s.
              - Proposal awaiting the user: a live 1→8→1 check with this model.
              - Live checks 1→8→1 (13/12, `archive/pods8_check.md`, `pods8_check_r2.md`): SVM → HPA scaling right (no
                flapping, cost −6/−8% vs HPA); in-band wakes at 6–8 pods that the agent, without scale, answered with a
                harmful restart (agent 540 / 220 s vs HPA 260 / 0 s).
            - **Closed 16/12 (the user):** keep 1–8 pods as they are; the agent gets scale, designed in topic 11. Topic 10
              stays last; next: topics 9 and 11 together.
        - **Measured:** 1 pod at 20% logins (k 1.60, safe 33.75 rps) and at 15% (k 1.36, safe 44.1)
          (`5-ml-training/cpu_cost/mix_capacity.py`, A40 §5–§6). Plain rps × k predicts the capacity within one step; the
          1-pod control's safe swings 52.5–63.75.
        - **Scenario `k6/mixshift.js`** (`SCENARIO=mixshift`, 32 min): logins 10% → 20% at 6:00, back at 20:00, at 45 /
          90 rps. `k6/lib/mix.js` takes `-e LOGIN_SHARE` or a per-request share.
        - **Checks, night of 2–3/12** (A40 §8; `archive/queue_a40_check*.sh`, tags `a40-check-2026-12-03`,
          `a40-check2-…`, `a40-check3-…`; report `archive/a40_check_report.py [TAG]` → `archive/<TAG>.md`; code hashes in
          `archive/a40-check-2026-12-03.sha256`).
          - Pass: cpuhog (restart at the 1st wake, no recalibration although k read 1.84), normal load + cpuhog (restart,
            pods first, a restart judged across a pod change is not saved to memory), normal load (0 wakes).
          - **Mixshift:** the recalibration works (1→2→3→2→1, switches off ~70–80 s after the mix returns). Violation:
            agent 410 s before the fixes, 200 s after; CPU HPA 30 s.
          - **Stuck failed:** 10 wakes, "No action: revision created 7 min ago, needs a human" (it was the run's own
            reset restart). Rerun after the fix.
        - **Fixes during the checks (all svm-hpa only; v15 as measured):**
          - The tool's check reads k of the last 30 s (`now_k`), and the factor starts at the switch-on (the 2-min median
            had refused a right recalibration).
          - `get_pod_breakdown` gives each pod's "x times the reference at this load".
          - The deployment line gives the template's `restartedAt` when no earlier revision is kept.
          - `mixshift.js` ends at 30 rps.
        - **Open for the user:**
          - α: at 20% logins the capacity ratio is ~1.87 vs k 1.6, both on 1 pod and on 2 pods; at 15% α = 1 fits.
          - The wake comes before k shows: the 1-min CPU window lags the p95, so the first wake restarted.
          - The one-pod guard; ChromaDB; the campaign criteria (A40 §9); `MIXSHIFT_RUNS=4` in `full_campaign.sh`.
      - The mix is a stated assumption (the user, 29/11: "no other mix"): the bands are learned for `k6/lib/mix.js`; a new
        mix, app or pod size means rerunning the pipeline. `thesis_notes/defense_qa.md` §Ε has the v16 answers. (A40
        adds the recalibration for a mix that changes while the system runs.)
      - Gotcha: never edit a bash script a running queue or run is executing. Bash reads it as it goes, so a change of
        length shifts where it resumes. Start a new queue script instead.
  - **Agent v15** (branch `nfr-v15`, since 2026-11-23; A35): **v14 on 750m pods with at most 5 pods**,
    retrained; agent, prompt, tools, detector, verification and the model's method unchanged.
    - Pod size from the pod-size study ("Pod sizing" below).
    - Capacity = the mean of 3 runs: safe 58.7 / 116.2 / 173.6 / 232.4 / 271.1 rps for 1-5 pods.
    - New healthy data for 1-5 pods. Gamma 0.14: the declared grid had no candidate passing every probe; it was extended
      between 0.1 and 0.2 with the same rule. Held-out wakes 4 > 2, all at band tops (ramp lag).
    - Healthy pod reference recalibrated (throttling ≤ 45%).
    - Scenarios 1->2->3->4->5->3->2->1 (48 min) and faults at 35.2 rps.
    - Measured in ONE round (`campaign-v15-2026-11-23`, tag `v15-round`) and then in the **full 4 + 4 campaign
      `campaign-v15-2026-11-26`** (git HEAD `edd3d29`; results below).
    - The SVM input study (A36, `5-ml-training/svm_inputs/`: `fetch_memory.py`, `study.py stage-a|stage-b`): all 63
      combinations of throughput, latency, errors, CPU, RAM and pods under a rule declared first; the current T, L, E, P
      ranks first, CPU and RAM add false wakes, and CPU per READY pod (the live query) blinds the detector in stuck.
    - The v14 model files are in `5-ml-training/v14/`.
    - **The remaining meeting topics (2026-11-27, A37 / A38; rules declared before any result):**
      - A37 (training data): `5-ml-training/data_study/` (`capacity_levels.py`: the capacity table at another safe
        level from the 3 recorded runs; `collect_3x.sh`: 3 superset collections via `collect_healthy_data.py --run N
        --starts --tops`; `study.py`: candidates safe level 0.25 / 0.3325 s × overlap r 0.7 / 0.8 / 0.9, d 0.3 / 0.5,
        saved to `data_study/candidates/<name>/`). k6 answered in `4-load-testing/archive/k6_open_model_check.md`
        (open model: VUs wait, the rate does not).
      - A38 (role, memory): `3-ai-agent/variants.py`, every variant off by default (v15's prompt byte-identical):
        `AIOPS_MODEL=<pkl>`, `AIOPS_ROLE=after-hpa` (with `run_experiment.sh hybrid`: the HPA scales, the agent is woken
        only for what capacity does not explain, no scale tool), `AIOPS_RULE_FIRST=on` (step 2A by code),
        `AIOPS_PROMPT=no-minimum|no-table|examples|free`, `AIOPS_MEMORY=episode`, `AIOPS_SCALE_DOC=max`. Offline: `4-load-testing/archive/`
        `v15_wakeups.py`, `rule_first_replay.py`, `hpa_first_replay.py`, `prompt_first_step.py`, `memory_first_step.py`;
        live: `archive/queue_a37_a38.sh`, reported by `archive/a37_a38_report.py [TAG]` (uses
        `violation_split_v15.split_run`).
      - Known: the scale tool's docstring still says "1 to 3 replicas" (from v14); the system prompt and the guard say
        5. Left as measured in v15 (its table shows 1-5 pods, so it never mattered there); `AIOPS_SCALE_DOC=max` makes it
        say 1 to `MAX_PODS` with v15's ±2, `AIOPS_PROMPT=free` 1 to `MAX_PODS` with ±4. **Without the table it
        matters:** the live `examples` run never scaled above 3 pods (630 s violation). The next version must say
        `MAX_PODS`.
      - **Live results (tag `a37-a38-2026-11-27`, 27/11 15:46 → 28/11 01:21, all on AC; 175 agent calls; n = 1-2 per
        variant, checks, not a campaign; summary in `thesis_notes/results_summary.md` §3):**
        - A37: `p025_d0.5` (the only candidate passing offline) cost 130.8 ± 2.1 vs 129.8, 1 UNSTABLE → not proposed;
          `p03325_d0.5` cost 124.3 but 140 s violation, woken with the NFR already broken → rejected by L1. v15's model
          stays.
        - **The backend's `http_request_duration_seconds` p95 is handler time only**: 0.097 s with 1 pod at 72 rps
          (above the 71 rps break) while the ingress read 0.44 s. So "backend p95 > 0.25 s" attributes nothing, and A35's
          "ingress slowdowns" reading holds only for the capacity-enough readings. `a37_a38_report.py` reports "over
          capacity + after a change" instead (v15 0 / 100 / 70 / 90 / 40 s).
        - after-hpa (`hybrid`): normal 137.5 replica-min (= HPA), 0 s, 0 calls; stuck 110 s, cpuhog 100 s (the HPA never
          scaled); the round 8 calls vs 23.
        - rule-first: normal 7/7 by code, 0 calls, 129.2, 0 s; with cpuhog at 6:00 (`rulehog`, run by
          `archive/queue_a38_rulehog.sh`) the same wrong 1→2 as the LLM in 0.1 s → UNSTABLE → LLM restart, 127 s, 4 calls.
        - memory as an episode, normal load + cpuhog at 6:00 × 2: 1→2 UNSTABLE then restart both times (148 / 180 s); the
          episode was 1.2 away (similar ≤ 0.37). Offline (`memory_first_step.py`, arms as recorded / disabled / "as
          similar", `--report` rebuilds the md): 5/5 / 5/5 scale, 3/5 investigate. **Root cause:** the facts say both
          "minimum 2" (from the trend) and "load inside the 1-pod band", and category A wins. Proposal (β) for the next
          version: no category A when the load is inside the current count's band (would change 7 wakes).
        - `examples` with `AIOPS_SCALE_DOC=max` (`archive/queue_a38_promptdoc.sh`, label
          `llm-v15-prompt-examples-doc5`): v15's path, 7/7 STABLE, 129.5, 110 s (at 1→2 and 2→3), 14 calls.
  - **Agent v14** (branch `nfr-v14`, since 2026-11-03; tag `v14-campaign` =
    measured code `a46ea82`; A33, A34): v13 with the final prompt (our
    own system prompt, the incident as its own message, one code format), every LLM call cut after 60 s, bare code
    fenced in code, the healthy event-loop lag in `get_pod_breakdown`, and (A34, 2026-11-08, the user's decision) the
    investigation with the data and the logs: two observation tools, the deployment's last change a line of the pod
    breakdown (`get_deployment_history` removed: it never changed a decision in phase 2), the logs from the last 10 min
    grouped by message with their first / last time and the rare requests; the fault injector leaves no trace in the
    logs. The prompt evaluation is closed (`prompt_eval.md`: per-case right action 94.0% = v13's, format failures 1 vs 5;
    the runs used v13's three tools). **Measured in `campaign-v14-2026-11-08`** (2026-11-08 13:16 → 2026-11-09 01:53,
    started by `v14_finish.sh`; the first round passed `smoke_gate.py --first`, A34; results below).
  - **Agent v13** = git tag `v13-live-check` (A32, A32.1, live-checked 2026-11-03, no campaign): v12's
    model, prompt and tools, with two changes the user asked for.
    - **A32:** the detector judges every reading after a pod-count change ("να κρίνει αμέσως αν είμαστε stable, το οποίο
      καθορίζεται από το SVM"). v12 skipped 90 s, counted from when it saw the change, i.e. after the agent's verification
      had already watched it. A change the verification watched is judged as usual; any other one (a person, the
      validation script, a rollback) is followed with the verification's rule.
    - **A32.1:** no fixed times in the judgement ("δεν μ' αρέσουν τα σκληρά χρονικά όρια, θέλω κάτι πιο δυναμικό"). After
      a change every reading holds only data since it took effect (the window starts there and grows to the usual
      minute; the first such reading 20 s after it, two scrapes). The verification is the user's rule on those readings:
      healthy → STABLE, a fall → worse, no rise over 3 readings → not improving, each against the measured noise of that
      comparison (`window_noise.json`). v12's "worse from 10 s / not improving from 60 s" existed only because 1 m windows
      mix the minute before the change in.
    - Offline (`4-load-testing/replay_v13.py` → `replay_v13.md`): 113/113 right actions of phase 2 STABLE (104 of them at
      +20 s; recorded 0–70 s), the false "not improving" of 1/11 18:04 now STABLE, the UNSTABLE test 3/3 (30 / 30 / 50 s);
      the detector's wake-ups as v12's in the validations and in 51/51 agent runs; one real NFR breach the 90 s had hidden
      (28/10 09:42) now wakes the agent. The user also **rejected** a fact saying the load exceeds the maximum capacity
      (2/11).
    - **Live check (2026-11-03, `archive/v13_live_queue.sh`, `archive/v13_live_stuck.sh`; A32.1):** validation 4/4 anomaly
      phases (63 / 75 / 76 / 67 s), 0 false wakes (the G wake is a real ingress breach: 1 m p95 0.54 s for 50 s, backend
      0.074 s); after each hand change the first judgement 28–36 s after the command (v12 ~100 s); replay = live to 10 s.
      Smoke runs (`smoke-v13-2026-11-03`): normal load 4/4 actions STABLE at +20 s (v12's 1→2: 40–50 s), NFR violation 120 s
      all at 1→2 (2 × ServiceUnavailable, agent 70 s), cost 71.3; stuck: restart, STABLE at +20 s (v12: 60 s), recovery
      130 s, 7.0% errors. No live UNSTABLE (no wrong action). Next: the v13 campaign, with the user's OK.
  - **Agent v12** (A31) = git tag `v12-campaign`: v11's model tested with **range probes
    that cover every case** (one healthy interval per pod count, no hole: v11 had one at 17.8–19.4 rps on 1 pod), trained
    with the 1-pod low end (1–4 rps), the minimum pod count below every band = the smallest, and the verification judging
    "worse" from 10 s after the rollout ("not improving" still from 60 s, A31.1). The prediction-based wake was analysed
    and **rejected by the user** (worklog 1/11).
    Replayed offline (`4-load-testing/replay_v12_campaign-2026-10-2[368].md`): every A31 criterion passes except the first
    normal-load wake, +10 s in 1 of 13 runs (accepted by the user). Live checks: `archive/v12_live_queue.sh` (see A31).
    **Measured in `campaign-2026-11-01`** = git tag `v12-campaign` (measured code `4d48374`; results below).
  - **Agent v11** (A30) = git tag `v11-campaign` (measured code `92b8c51`, **campaign-2026-10-28**, results below): v10's
    design with the health model's inputs in NFR units and no tuned weights (only gamma is chosen) and the explanation
    from the model. Its model files in `5-ml-training/v11/`, its live validation in `archive/detector_validation_v11/`, its
    comparison in `4-load-testing/archive/comparison_campaign-2026-10-28_v11/`.
  - **Agent v10** (A28 / A28.1, A29) = git tag `v10-campaign` (measured code `4308c93`, campaign-2026-10-26): one SVM that
    alone decides, the NFRs in its data and input scale, the score read as a distance, the user's verification rule, the
    minimum pod count from the model. Its model files in `5-ml-training/v10/`, its live validation in
    `archive/detector_validation_v10/`, its comparison in `4-load-testing/archive/comparison_campaign-2026-10-26_v10/`.
  - **Agent v9** = git tag `v9-campaign` (measured code `5cf4960`, campaign-2026-10-23); its model files in
    `5-ml-training/v9/`; its comparison in `4-load-testing/archive/comparison_campaign-2026-10-23_v9/`.
- **Phase 1** is git tag `v8.1-campaign` (agent v3–v8.1, CPU-based per-replica SVMs, login-only closed-model load, rule /
  static baselines, badconfig scenario). Documented in `design_decisions.md` A1–A23,
  `thesis_notes/removed_and_archived.md` and `thesis_notes/history/phase1/` (results summary, study guide, defense Q&A,
  the English research framing `THESIS_SUMMARY_EN.md`, the early notes of 1–4/10). Its data:
  `5-ml-training/phase1/`, `4-load-testing/evaluation_results*.csv`, `comparison.md`, `3-ai-agent/incident_log_phase1.csv`.

## Layout (numbered folders = pipeline order)

| Folder | What it is |
|---|---|
| `1-infrastructure/` | kind cluster config (ports 80/443), kube-prometheus-stack values, ServiceMonitors (backend `/metrics`; `ingress-metrics.yaml` for ingress-nginx :10254), ingresses (ChromaDB until 2026-12-10, A42) |
| `2-target-app/` | The **system under management**: "myWorld Travel" (from a Software Engineering II course project). `software-backend/`: Node 18 / Express, in-memory DB, bcryptjs login, prom-client metrics, `/health` (shallow), `/ready`, `POST /chaos/stuck`, `POST /chaos/cpuhog` (declared before the request log and the metrics, so an injection leaves no trace; A34; since 2026-11-18 the job's log line no longer says "event loop blocked 600ms per iteration"). `software-frontend/`: React + Vite behind nginx. The k8s manifests sit at this folder's top level (`backend-deployment.yaml`: 750m CPU since v15 (1 core until v14), memory request 512Mi / limit 1Gi, readiness and liveness probes, `SEED_DATASET=load`). |
| `3-ai-agent/` | The runtime: `anomaly_detector.py` (main loop) → `agent.py` (facts, prompt, CodeAgent, LLM retries) → `agent_tools.py` (4 tools, guards, verification, memory). Shared modules: `nfr_metrics.py` (every PromQL query), `health_model.py` (the SVM transform, score, explanation, embedding, trajectory judgement). (`memory_snapshot.py` and the incident memory: removed 2026-12-10, A42.) |
| `4-load-testing/` | k6 scenarios in `k6/` (generated, frozen); `manual/` (2026-11-20): the same scenarios for hand tests, one command each (`cd 4-load-testing/manual && k6 run baseline.js / demo.js / stuck.js / cpuhog.js`; stuck and cpuhog send the fault themselves at 4 min, `-e FAULT_AT=`; baseline / demo take `-e FAULT=`); the experiment harness, campaign scripts and reports (see "Evaluation harness") |
| `5-ml-training/` | Capacity discovery, healthy data, training (see "ML pipeline"); artifacts; `phase1/` (archived phase-1 pipeline and data) |
| `thesis_notes/` | `README.md` (start here), `system_overview.md` (the whole picture: before / after / now), design decisions (A1–A31), worklogs, results summary, study guide, defense Q&A, manual testing guide, figures; superseded versions in `history/` |
| root | `deploy.sh` (full cluster bootstrap) |

## Hostnames (ingress, need `/etc/hosts` → 127.0.0.1)
`mwtback.aiops` (backend :3001), `myworldtravel.aiops` (frontend), `prometheus.aiops`, `grafana.aiops`
(`chromadb.aiops` until 2026-12-10). All Python code talks to Prometheus through these hostnames. Nothing uses port-forwards.

## NFRs and the metric contract
- **NFRs:** p95 latency < 0.35 s and errors (5xx) < 1%, as users see them, i.e. at **ingress-nginx**. Cost NFR: at most
  5 pods of 750m since v15 (3 pods of 1 core until v14; see "Pod sizing"). **Defined once in `nfr_metrics.py`** (`NFR_P95`, `NFR_ERRORS`, `MAX_PODS`, and the safe
  level `SAFE_P95` 0.25 s / `SAFE_ERRORS` 0.1%); the ML scripts, the agent, the evaluation and the reports import them.
- The controller is pinned to `controller-v1.15.1` (`deploy.sh` patches in `--enable-metrics=true` and `--time-buckets`
  equal to the backend's buckets: 0.025 … 0.35 … 3, 5, 10 s).
- **Every query lives in `3-ai-agent/nfr_metrics.py`**: throughput (every status), error_rate, latency_p95 (1 m windows,
  `host="mwtback.aiops"`), replicas = desired (`kube_deployment_spec_replicas`), ready_replicas; rps_per_pod derived;
  avg CPU per pod for diagnosis and the HPA target only. `fetch_reading()` returns None if a required metric is missing
  (missing error rate = 0). `fetch_range()` is used by `evaluate_run.py`.
- The detector, the verification, the ML scripts and the evaluation all use these functions, so a reading means the
  same thing everywhere. (In phase 1 the queries were copy-pasted in 4 places.)
- Per-pod diagnosis (`get_pod_breakdown`) still uses the backend's own metrics: CPU, throttling, req/s, CPU per request,
  p95, 5xx, event-loop lag, memory.

## Load
- **Open model:** k6 arrival-rate executors. A closed model hides overload, because slow responses reduce the offered
  load.
- **Request mix:** one source, `k6/lib/mix.js`: 30% search, 25% place, 15% reviews, 10% recommendations, 10% login,
  5% review post, 5% favourite post, with a token pool (`TOKENS_FILE`, created before the idle wait so no login burst
  lands in the measured window).
- **Data:** a generated catalogue (backend `SEED_DATASET=load`: 5015 places, 50206 reviews, 1002 users
  `loaduser<i>@example.com` / `password123`), with in-memory indexes and search pagination.
- **Cost:** the mix costs ~10 ms CPU per request; login (bcrypt) is 10% of the requests but ~70% of the CPU
  (`design_decisions.md` A25).
- **Scenarios** are generated from the capacity table by `k6/make_profiles.py`, then frozen:
  - `baseline.js` (38 min): 42.8 → 123.5 → 210 → 105.2 → 42.8 rps, needs 1→2→3→2→1 pods;
  - `demo.js`: the same shape, shorter, for hand demos (not comparable);
  - `stuck.js` and `cpuhog.js`: 57 rps on 1 pod for 16 min, fault at t = 4 min;
  - `detector_validation.js`;
  - `constant_rate.js` / `ramp_rate.js` for the ML scripts, `endpoint_costs.js`.

## ML pipeline (`5-ml-training/`)
Run the steps in order, with the detector **off** and no other traffic. Each script drives k6 itself through
`k6_driver.py` (`make_token_pool`, `run_k6`, `scale`, `restart_and_wait`). Keep Docker's CPU allocation fixed. (Until 2026-12-10 the
incident memory had to be emptied after retraining; A42.)
1. **`capacity_discovery.py`** (~75 min): for 1–4 pods, fresh pods, then the mix at fixed rates in 90 s steps.
   - safe = the highest rate with p95 ≤ 0.25 s and errors ≤ 0.1% (headroom below 0.35 s for the time a scale-up takes);
   - a breaking reading counts only if a second step at the same rate also breaks.
   - Result (2026-10-23): 1 / 2 / 3 / 4 pods = **95 / 165 / 255 / 315 rps** safe; 0.35 s breaks at 100 / 195 / 270 / 335.
   - Writes `capacity_table.json` (also the p95 and CPU per pod at the safe rate) and `capacity_discovery_log.csv`.
2. **`collect_healthy_data.py`** (~75 min): per pod count, a continuous arrival-rate ramp up to the safe rate and back,
   one reading every 15 s; then the **1-pod low end as a staircase of constant rates** (4 → 3 → 2 → 1.5 → 1 rps and back,
   120 s each, readings once the 1 m windows hold only that level; `--low-end-only` appends just this, 2026-11-01).
   - Bands overlap (anti-flapping deadband): N pods start at 70% of safe(N−1), so the bands are 1 pod 1→95, 2 pods
     66.5→165, 3 pods 115.5→255.
   - Why the staircase (A31): throughput is a 1 m rate, so on a ramp it lags the target; the ramps of 2026-10-23 never
     showed 1 pod below 3.9 rps, and the model then called 1 pod at 1–3.9 rps an anomaly.
   - Writes `baseline_metrics_healthy.csv` (218 readings: 188 ramp of 2026-10-23 + 30 staircase of 2026-11-01, column
     `segment`; 0 errors).
3. **`train_health_baseline.py`** (seconds; v12, A31): keeps healthy rows **within the safe level** (p95 ≤ 0.25 s,
   errors ≤ 0.1%, ≥ 1 rps, every pod ready: 210), then chooses gamma for **one One-Class SVM** that alone decides at run time.
   - **Inputs in NFR units, no tuned weights** (`health_model.transform`): ln(throughput);
     latency `ln(max(p95, 0.25) / 0.25) / ln(0.35 / 0.25)` and errors `(max(err, 0.1%) − 0.1%) / (1% − 0.1%)`, i.e.
     0 = the safe level, 1 = the objective, everything within the safe level the same (faster is never worse);
     `POD_SEPARATION` (100) × replicas (one healthy region per pod count).
   - **What it learns:** every healthy reading sits at the safe level of both NFRs, so from the data the SVM learns the
     healthy load band of each pod count (which the latency set through the safe level); latency and errors count as the
     distance above the safe level (A28.1 note, `study_guide.md` §4.4).
   - **Why a scan along the load covers every reading (A31):** every support vector then sits on the load axis, so for N
     pods the kernel sum is exp(−γ·r²) · K_N(ln rps), r = the distance above the safe level: healthy ⟺
     r² ≤ ln(K_N/ρ)/γ. The load band, the latency / errors tolerated at each load and the monotonicity all follow from
     K_N; the script checks the premise and scans 0.5–1000 rps in 0.25% steps.
   - **Each candidate is judged by 34 range probes** (A31; the result of a probe = the worst point of its range), per pod
     count: healthy across the whole band [1.05·lo, 0.95·hi]; **one healthy interval (no hole, no island)**; every load
     ≥ 1.1·hi anomalous; every load ≤ 0.8·lo anomalous (N ≥ 2); **p95 0.35 s and 1% errors anomalous at every load**;
     N+1 healthy after a scale-up and N−1 after a scale-down (the bands overlap); 1 pod healthy at 1.05–4 rps (idle); the
     measured faults (stuck, outage, stuck as measured 4.6 s / 48%, cpuhog 0.7 s); plus **monotonicity in latency and
     errors** on a grid and held-out false alarms ("up" ↔ "down" readings). v11's 40 point probes missed the 1-pod hole.
   - **Pre-declared selection rule (A28, kept in A30, A31):** all probes → monotone → fewest held-out wakes → largest probe
     margin over the decision noise → fewest held-out flags → smaller γ. Grid γ ∈ {0.1, 0.2, 0.5, 1.0}, ν 0.02.
   - **Selected (v12):** γ 0.1, the only candidate passing every probe (γ 0.2 has a hole at 8–10 rps on 1 pod, γ 0.5 two,
     γ 1.0 three); 6 support vectors; 34/34, monotone, held-out 2 wakes (16/210 flags), margin / noise 0.642. Healthy bands
     (rps): 1 pod **1.0–87.3**, 2 pods 73.5–162.1, 3 pods 123.3–251.3. `noise_eps` 0.142; memory "similar" ≤ 0.42.
     (v11: γ 0.5, 40/40 point probes, bands 3.9–87.0 / 73.3–161.5 / 123.7–251.5. v10: γ 0.2 with weights load 1 /
     latency 2 / errors 1 / pods 8 from a 144-point grid, margin / noise 1.04.)
   - The method declared first (learn "normal latency for this load" below the safe level, with lower-latency copies)
     **failed** monotonicity and held-out; A28.1 records it and the change.
   - Writes `health_model.pkl` (gitignored), `training_report.json` and `baseline_metrics_healthy_filtered.csv`.
4. **`measure_window_noise.py`** (seconds from its saved readings; v13, A32.1): the noise of a comparison of readings
   after a change, in the model's score units, by seconds since the change (a fall 10 s apart: 0.38 at +30 s → 0.10 at
   +60 s; a rise 30 s apart: 0.47 at +50 s → ~0.25), from the steady anomalous periods of the HPA fault runs (345
   sequences, 27 runs). Writes `window_noise.json` (loaded with the model, which it must match: rerun after retraining)
   and keeps its readings in `window_noise_readings.json` (Prometheus keeps 10 days).

**The score (`health_model.score`)** is the SVM's own decision read as a distance: 0..1 when healthy (1 = typical for the
pod count), below 0 = minus the distance from the healthy region (the log of the RBF kernel sum, so it does not flatten:
stuck 100% errors ≈ −111, cpuhog p95 0.7 s ≈ −3). Same sign as the SVM's `decision_function`. The v12 SVM (γ 0.1, smoother)
flags latency above ~0.33 s in the middle of the 1-pod band (0.31 s at 57 rps), ~0.285 s mid-band on 2 and 3 pods and
~0.27 s at every band edge; errors above ~0.83% / 0.45% / 0.27% likewise (v11: ~0.28 s / 0.4% mid-band; v10: 0.30–0.325 s).
The NFRs are anomalous at every load (R ≤ 0.81 < 1). (v9's score was the raw decision function: +0.01..0.06 healthy,
−0.537 for every fault; A26.)

## Runtime flow
**Detector** (`anomaly_detector.run_monitor`, every 10 s):
- **Skips** a reading if a metric is missing or if throughput < 1 rps (`MIN_THROUGHPUT_RPS`). Nothing else is skipped.
- **After a change (v13, A32, A32.1)** its readings hold only data since the change took effect
  (`nfr_metrics.clean_window`: the window starts there and grows to the usual minute; none before 20 s).
  - A change the agent's verification watched (STABLE, or UNSTABLE with a re-wake; scale or restart): the agent returns
    `changed_at` (its rollout, `time.monotonic` of the same process), and the readings after it are judged as usual.
  - Any other pod-count change (a person, the validation script, the rollback of a failed scale-down) is **followed** from
    the reading that shows its pods ready (or after 90 s) with the verification's rule (`health_model.judge_trajectory`):
    healthy → normal monitoring at once; anomalous but moving towards healthy → wait, not counted; worse / not improving /
    still anomalous after 4 min → a confirmed anomaly. Columns `window` and `follow` in the dry-run CSV. A rollback
    restores the count the detector saw before the run, so the agent reports it (`rolled_back`; until 2026-11-10 it was
    not followed; never happened in a campaign).
  - v12 skipped every reading for 90 s (`REPLICA_SETTLE_SECONDS`, removed).
- **Outages are anomalies, not low traffic:** when no pod is ready, the ingress answers fast 503s, and throughput counts
  every status.
- **Wakes the agent** after 3 anomalous readings in a row (`ANOMALY_STREAK_REQUIRED`); then a 60 s cooldown
  (`AGENT_COOLDOWN_SECONDS`, a bound on LLM calls, e.g. while an anomaly the agent answered with "No action" lasts).
- **The JSON the agent gets** holds the reading, the score, its explanation (`health_model.explain`, in physical units:
  the load against the model's band for the pod count, latency and errors against the safe level, with the objectives)
  and the **load trend** (least-squares slope of throughput over the last
  60 s, rps/min).
- **Re-wake:** if the agent's verification says UNSTABLE (worse or not improving), the next anomalous reading wakes it
  again at once (no streak or cooldown), at most `MAX_REWAKES` = 2 times in a row. A normal reading cancels it.
- **`--dry-run`** never imports the agent. It logs every evaluated reading to `5-ml-training/dry_run_readings.csv` (an
  existing file is moved aside, never overwritten).
- SIGTERM is handled like Ctrl+C (prints a summary).
- **Blind spot:** a request is counted when it finishes. A process that never answers is seen only when nginx times out.

**Agent v14** (`agent.trigger_ai_agent`, returns `{"resolved", "rewake", "verdict", "changed_at", "rolled_back"}`; decision procedure as
v9, the rest as v10, with v12's minimum pod count, v13's detector and verification, A33's prompt and A34's tools):
- **Computed facts** (`agent._computed_facts`):
  - the score and its explanation (with the objectives); ready vs desired pods;
  - the **minimum pod count** = the smallest count the **health model** calls healthy for max(rps, rps + max(0, trend)
    × 1.5 min) (`health_model.min_healthy_pods`; the headroom is in the model's safe-level data; the 1.5 min spans the
    1 m window's lag on a ramp, the agent and a new pod). When no count is healthy: the smallest count whose band does
    not end below the load, i.e. 1 below every band and 3 above them (v12; v10 / v11 said 3 in both cases). v9 used 15%
    over the capacity table. The trend changed the minimum in 3 of 113 wake-ups since v10, all right;
  - where the load sits in the model's healthy band of the current count: above / below / inside.
- **Prompt v14** (A33, 2026-11-03; v9–v13's in `4-load-testing/archive/prompt_v13/`):
  - **our own system prompt** (`agent.SYSTEM_PROMPT`, in place of smolagents' generic one; `make_sre_agent` builds the
    CodeAgent with it and `code_block_tags="markdown"`): the role, the NFR objectives, what each pod count serves (the
    model's healthy band next to the measured load where the p95 objective breaks), how to decide, how to work (each
    reply a "Thoughts:" line and one ```` ```python ```` block, the form of smolagents' own correction message; one tool
    per step), the tools from their docstrings. A reply that is bare Python calling something gets its fence in code
    (`agent._fence_bare_code`, counted as `fenced`): CodeAgent appends a closing fence to it and then cannot parse it
    (the first draft, reasoning as comments, lost a step that way in 17 of 44 capacity runs of the evaluation);
  - **one message per wake-up with the incident only** (`agent.incident_message`): the reading in units with its window
    (the detector sends `window`), the facts, "Your recent actions" (the last 15 min with their verdicts, in-process:
    `agent.RECENT_ACTIONS`), the incident memory, and as the last line the task with its three key constraints;
  - how to decide (v9's procedure): classify (A) capacity, when the minimum ≠ current and the pods are ready: scale to
    the minimum, no investigation, and scale down when over-provisioned; (B) anything else: both observation tools (the
    pods with the deployment's last change; the logs), then act on the cause: restart on evidence of a bad process state (ERROR lines or a stuck / runaway job in the logs,
    unready pods, event-loop lag or CPU per request several times healthy); scale if it is capacity after all. A recent
    deployment change → "No action taken … needs a human decision", because there is no undo tool. A short breach
    without evidence → no action;
  - why (A33): until v13 smolagents asked for `<code>` blocks and our prompt for ```` ```python ````, and 15 of 581
    phase-2 steps (9 runs) failed on a stray `python` line; plus two capacity numbers for one thing, raw JSON, the
    phase-1 "signature", generic examples and shouting. Evaluated against v13's prompt on 43 recorded wake-ups with the
    real LLM before any live run, with v13's three observation tools (`4-load-testing/prompt_eval.py` →
    `prompt_eval.md`; closed by A34).
- **4 tools** (top of `agent_tools.py`): `get_pod_breakdown`, `get_kubernetes_logs`, `scale_kubernetes_deployment`,
  `restart_kubernetes_deployment` (rolling).
  - `get_pod_breakdown`: per pod CPU, throttling, req/s, CPU per request, p95, 5xx, event-loop lag, memory, restarts,
    age, revision, with the healthy reference; and one line on the deployment: the current revision, when it became
    current, what changed from the one before (image, env, limits or a plain restart).
  - `get_kubernetes_logs` (A34): the last 10 min of every pod, warnings and errors grouped by message (count, first and
    last time, endpoints, one example) and the rare requests of the window (endpoints called ≤ 3 times among ≥ 300).
    Until A34 the last 10 problem lines of the last 200 lines: at 57 rps the last 1.8 s.
  - `get_deployment_history` was removed by A34 (2026-11-08, the user: «περιττό και πολύ συγκεκριμένο»): its call was
    required before each of the 50 phase-2 restarts and it never changed a decision.
  - Guards: namespace and deployment hard-coded; replicas 1–3 (`MAX_REPLICAS`); at most ±2 per call; cooldowns 30 s
    (scale) and 60 s (restart).
  - `add_base_tools=False`, `max_steps=10`.
  - Pod restart and rollback were removed in phase 2 (the user's decision).
- **Three behaviour guards** (smolagents `step_callbacks` + `final_answer_checks`, off with `AIOPS_ACT_GUARD=off`):
  1. no action or final answer in the same step as an observation;
  2. no claimed action without a tool call (a final answer must start "No action taken" if nothing ran);
  3. no restart before both observation tools ran (until A34 all three).

  Each was added after the LLM broke the rule in a measured phase-1 run. `tests/test_final_agent.py` replays those
  incidents through a real CodeAgent.
- **Verification** (`agent_tools._check_stabilization`, run by code after the LLM, even if it crashed after acting):
  - waits for the rollout (≤ 90 s); then reads the detector's features **on data since the rollout only** (v13, A32.1:
    the first reading 20 s after it, then every 10 s, the window growing to the usual minute) and scores them;
  - `health_model.judge_trajectory(bundle, points)`, **the user's rule, one reading at a time** (v10), with no fixed times:
    - a healthy reading (score ≥ 0) → **STABLE**;
    - a fall since the reading before by more than the noise of that comparison → **UNSTABLE: worse**;
    - no rise over the last 3 readings (30 s) by more than the noise of that comparison → **UNSTABLE: not improving**;
    - else WAIT; still anomalous 240 s after the rollout → UNSTABLE.
  - The noise depends on how much data the readings hold (`health_model.change_noise`, `window_noise.json`, measured).
  - v12 judged the usual 1 m readings, which mix the minute before the action in, so it judged "worse" only from 10 s and
    "not improving" only from 60 s (A31, A31.1; a right scale 1→2 was called UNSTABLE at +40 s in the smoke run of 1/11).
  - A failed scale-down is undone by code (`agent._rollback_failed_scale_down`: restores the pod count, not a version).
    Any other UNSTABLE asks for a re-wake.
  - Success is decided by `agent_tools.run_outcome`, never by parsing the LLM's text.
- **Memory: removed on 2026-12-10** (A42, the supervisors on 7/12: "no future, take it out, not even in the paper").
  - Until then: ChromaDB collection `incidents_nfr`; the embedding was the model's feature vector; lookup of the top-2
    resolved incidents before the run, save after it; on for normal load, off for faults.
  - In v16 / v16.1 it found nothing in 72 wake-ups. The history from phase 1 (RAG, research question 2) is in A42, and the
    list of what went is in `removed_and_archived.md` §16.
  - The agent's only memory now is "Your recent actions" (`agent.RECENT_ACTIONS`, 15 min, in-process, A15).
  - The measured code with the memory: tags `v16-campaign`, `v16.1-campaign` and older.
- **LLM:** primary `gemini/gemini-3.1-flash-lite`; fallback `gemini/gemini-3.5-flash-lite` since 2026-12-21 (`gemini-2.5-flash` in
  every campaign until then; `AIOPS_FALLBACK_MODEL=<model>|off`). A 429 of the primary goes to the fallback at once.
  - `RetryingLiteLLMModel` retries transient errors and empty responses after 5 / 15 / 30 s, then tries the fallback;
    it is the only retry policy (smolagents' own uncounted 60 s / 120 s retry of 429s is off, `retry=False`), and the log
    names the quota a 429 hit.
  - **Each call is cut after 60 s** (`CALL_TIMEOUT_SECONDS`, v14, A33; proposed in A27) and retried like a 503. Until v13
    litellm's 6000 s default applied: a stalled call lost a cpuhog run on 23/10 and held single evaluation runs 31–163 min
    on 3–4/11.
  - **The key is on Gemini's free tier:** 15 requests a minute and 500 a day for each of the two models (reset at 10:00 Greek
    time).
- **`3-ai-agent/incident_log.csv`:** one row per agent run (reading, score, memory hit (empty since A42), actions, verdict, recovery,
  re-wake, LLM calls / retries / fallback / fenced replies (v14), seconds, final answer). It is the source of the per-incident numbers. A run cut
  by SIGTERM leaves no row; `campaign_report.py` finds such wake-ups in the run's `controller.log`.

## Pod sizing: 750m per backend pod (v15; 1 core until v14)
- **Request = limit = 750m since v15** (A35). Until v14 1 core: Node runs JavaScript on one thread, so a 1-core pod
  measured the app's real limit.
- **Login cost:** ~71 ms CPU (bcrypt). It fits in one 100 ms CFS period at 1 core and at 750m (75 ms quota), not at 500m.
- **Don't change the size** without redoing capacity, data collection and training.
- **Pod-size study (2026-11-22, after the supervisors' meeting; `5-ml-training/pod_sizing.py`, results in
  `5-ml-training/pod_sizing/`, worklog 22/11; adopted in v15, A35).**
  - One pod per size, judged by a rule declared before measuring:
    - p95 at 5 rps ≤ 0.15 s;
    - safe rps per core ≥ 80% of 1 core's;
    - ≥ 5 pod counts under the laptop's ceiling;
    - pick the largest size passing all three.
  - Results, safe / break rps for one pod:

    | Size | Safe | Break | p95 at 5 rps |
    |---|---|---|---|
    | 1000m | 90 | 100 | 0.10 s |
    | 875m | 74.6 | 87.8 | |
    | 750m | 60–64 | 71 | 0.11 s |
    | 500m | 30 | 32.5 | 0.23 s (throttling: fails) |
    | 250m | none | | 0.62 s |

  - **750m wins.** Its safe rps for 1–8 pods: 64 / 116 / 172 / 232 / 270 / 292 / 319 / ≥ 349 (linear up to 4 pods). The
    laptop held 349 rps with 8 pods, so the "~315 rps ceiling" was the 4 one-core pods.
  - Throttling appears even at 1 core near capacity (17–20% of CFS periods at 0.6–0.7 core).
  - **The user's decision (2026-11-23):** at most **5 pods** of 750m. Growth is linear up to 4 pods; the 5th gives 93% of
    linear. The scenario is 1→…→5→…→1, with a peak of ~252 rps (v15). (Proposed before that:
    `MAX_PODS` 6 with scenarios up to 5 pods.) Why not 8:
    - from ~300 rps in total the same pod at the same ~50 rps gets slower: the wait for its event loop rises from 26–39 ms
      to 55 ms (315 rps) and 80–120 ms (345 rps), its CPU per request from ~9 to ~11 ms, so the safe rate per pod falls to
      48.7–52.5 (6 pods) and 45.5–49.3 (7). Measured from Prometheus on 2026-11-28
      (`5-ml-training/pod_sizing/scale_750m_20261122_2131_machine.json`): not nginx (ingress p95 = upstream p95 within
      1.9 ms), not the spread over pods (≤ 0.6%), not a full VM (≤ 4.6 of 8 cores busy, steal 0), not ingress /
      monitoring CPU (≤ 0.12 / 0.07 core). The Mac-side cause was not measured. (Corrected 2026-11-29: the notes said "each
      pod adds ~8–9%" (that was +8–9% of the total, one ladder step: the resolution of the measurement) and "k6 drops
      requests at ~288 rps" (it dropped only where p95 had already risen; 0 dropped with 8 pods at 349 rps));
    - the 6–8 pod bands would nearly coincide (189–292 / 204–319 / 223–349 rps);
    - 8 pods fill the node, leaving no room for a rolling restart's surge pod.

    Details: worklog 22/11.
- **Ceiling of 5 pods since v15** (`MAX_PODS` → `MAX_REPLICAS`; the capacity table the agent sees is cut to 1–5).
  v14: 3 pods of 1 core, where 4 pods still added capacity (315 rps), so 3 was a cost NFR.
- **HPA target:** CPU 60% (`4-load-testing/baselines/hpa.yaml`: 1–5 pods since v15, scale-down stabilization 120 s).
  - v15: it scales up at 1.1 × 60% × 0.75 = 0.495 core per pod, ~52–56 rps per pod, below the ~58 rps a 750m pod
    serves safely.
  - v14: ~0.66 core ≈ 80 rps per pod of 1 core; 2 pods (82.5 rps per pod) bound (A25).

## Model choice (why a One-Class SVM)
- **Phase 1 replaced an Isolation Forest** (2026-09-30). An IF scores any value beyond the training range like the edge
  point, so it cannot see one-directional drift (waste, stuck); evidence in A2/A3 and `thesis_notes/figures/detector_evidence.py`.
- **Phase 2 replaced the per-replica models with one SVM** that takes the pod count as an input, as the supervisors asked.
  The two forms (load per pod / total) were compared under a pre-declared rule (A26).
- **v10 (A28 / A28.1):** the NFRs are built into the model instead of rules around it. An RBF SVM cannot both learn
  "normal latency for this load" and be monotone in latency (the declared method failed), so latency counts only above the
  safe level; the score is read as a distance.
- **v11 (A30):** the same, with the units taken from the NFRs instead of tuned weights (0 = safe level, 1 = objective, for
  latency and errors); only gamma is chosen.
- **v12 (A31):** the same model, tested with range probes that cover every case (exact, because every support vector sits
  at the safe level) and trained with the 1-pod low end; the rule then chose γ 0.1, the only gamma with no hole.
- **Live validation** (`detector_validation.sh`): v11 (2026-10-27) 4/4 (52–75 s), 0 false wakes (A30); v10 (2026-10-26)
  4/4 overload and waste phases caught (52–84 s), 0 false wakes in normal phases (A29); v9 (2026-10-23) 4/4 (52–75 s),
  0 (A27).

## Evaluation harness (`4-load-testing/`)
- **`run_experiment.sh <llm|hpa> [notes]`:**
  - clean reset: rolling restart, 1 replica, rollout history reset, token pool, 120 s idle;
  - starts ONE strategy, runs `k6/<SCENARIO>.js` (`SCENARIO=baseline|stuck|cpuhog`; the fault is injected at t = 4 min),
    stops it, scores it;
  - writes `eval_[<scenario>_]<strategy>_<time>/`: controller.log, k6.log, `k6_summary.json`, `series.json`,
    `events.txt`, `pods_at_end.txt`, `power.log` (AC or battery every 30 s), window and score;
  - appends one row to `results_nfr.csv` / `results_nfr_stuck.csv` / `results_nfr_cpuhog.csv`;
  - env: `AIOPS_ACT_GUARD`, `LABEL` (`AIOPS_MEMORY` until A42) (default `llm-v14` / `hpa`; `*-INVALID` rows are excluded).
    `compare_results.py` / `campaign_report.py` take `AGENT_LABEL` (default `llm-v14`; `llm-v12` for campaign-2026-11-01, `llm-v11` for campaign-2026-10-28,
    `llm-v10` for campaign-2026-10-26, `llm-v9` for campaign-2026-10-23).
  - Never run two strategies at once (`queue.sh` runs them back to back).
- **`evaluate_run.py`** scores a window at the ingress:
  - `nfr_violation_s` (p95 > 0.35 s or errors > 1%), `errors_pct`;
  - p95 mean / p99, `replica_minutes` (cost), under / over-provisioned and `correct_prov_pct` (vs the capacity table);
  - scale actions with timestamps, unready seconds, liveness restarts, `on_battery_s`, k6 client p95 / failed / dropped;
  - for faults, `recovery_s` (NFRs hold for 60 s);
  - for agent runs, the incidents from `incident_log.csv`.
- **`full_campaign.sh [TAG]`:** the comparison in one go.
  - `NORMAL_RUNS` × baseline and `FAULT_RUNS` × each fault per method, agent and HPA alternating.
  - (Until A42, 2026-12-10: memory emptied at the start, on for normal load, off for faults.)
  - Every run waits for AC power; an agent run waits until `llm_ready.py` gets 3/3 answers from the primary model.
  - sha256 of code, model and scenarios are logged.
  - At the end it runs `compare_results.py TAG` (→ `comparison_nfr.md` + timelines, **this campaign's runs only**) and
    `campaign_report.py TAG` (→ `<TAG>.md`: per agent run, right action at the first wake-up after the fault, recovery,
    fallback use, guard refusals, wake-ups before the fault, wake-ups without a finished agent run, provenance check).
  - Stop: `pkill -f full_campaign.sh; pkill -TERM -f run_experiment.sh; pkill -f "k6 run .*4-load-testing/k6/"` (bash runs the run's cleanup trap only after k6 ends; the k6 pattern was broken until 2026-11-29).
- **`detector_validation.sh` + `analyze_validation.py`:** scripted dry-run validation, phases A–I.
- **`replay_model.py [TAG]`:** the current health model, verification rule and minimum pod count replayed offline on
  the three live A–I validations (23/10 v9, 26/10 v10, 27/10 v11) and on a campaign's recorded runs (`series.json`,
  controller.log, incident_log), with the previous model (`5-ml-training/v11/`) replayed on the same series as the
  reference for the first wake-up → `replay_v12_<TAG>.md` (A31 criteria 2–5; `replay_v11_*.md` = A30's, `replay_v10.md`
  = A28's); also the user's demo run of 1/11 (`archive/manual_demo_2026-11-01/series.json`). Replay times sit on the
  series' 10 s grid, so they can differ from the live log by up to 10 s. Since v13 its detector follows a pod-count change
  and its verification judges readings of post-change data only (`clean_reading`, from Prometheus, kept in
  `archive/clean_window_readings.json`; the `replay_v12_*.md` files were made with v12's logic).
- **`replay_v13.py`** (A32, A32.1): v12's detector and verification against v13's on every action of phase 2 with data
  (117), the detector after the 113 STABLE ones, the live validations (series saved as `detector_validation_series.json`
  next to each validation) and the four campaigns → `replay_v13.md`. (A32's 1 m version: `archive/a32_replay_follow/`.)
- **`prompt_eval.py`** (A33, closed by A34): v13's prompt against v14's with the real LLM on 43 recorded wake-ups
  (recorded tool outputs of v13's three observation tools, real action tools on a mocked cluster) → `prompt_eval.md`.
  Now `--cases` and `--report` only (no LLM); the code of its runs is commit `ab2717a`. The lag check (`v14-lag`) was
  declared and never ran.
- **`smoke_gate.py TAG`:** did a new version's smoke runs go right (one run per scenario, every action STABLE, no agent
  crash, faults recovered by a restart, no battery)?
- **`v14_finish.sh`:** v14's campaign in one command (quota check → `full_campaign.sh campaign-v14-<date>` → the gate
  on its first round, `smoke_gate.py --first`, which stops the campaign on a FAIL). `llm_ready.py --calls-today` / `--seconds-to-reset` (no LLM call): the
  agent's requests since the daily reset (incident_log.csv), the time to the next one.
- **Gemini's free tier** (the key's plan): 500 requests a day for the primary, 500 for the fallback, reset at 10:00 Greek
  time. A campaign uses ~120–200 (v14's: 72 in the agent runs + ~45 `llm_ready`; v12's: 140 + `llm_ready`). Count an experiment's
  calls before running it.
- **`inject.sh stuck|cpuhog|reset|status`:** hand testing (`thesis_notes/manual_testing.md`).
- **Prometheus keeps 10 days.** Every run's series is in its `series.json`.

## Results of the phase-2 campaigns (A35 / A34 / A31 / A30 / A29 / A27, `thesis_notes/results_summary.md`)

**`campaign-v15-2026-11-26` (agent v15, 4 + 4 runs per scenario; 2026-11-26 11:27 → 2026-11-27 05:14; code unchanged by
sha256; smoke gate pass):**

| | HPA | Agent v15 |
|---|---|---|
| Normal load (1→5→1, 48 min): NFR violation | 30 ± 54 s (0 / 0 / 110 / 10) | 112 ± 76 s (100 / 220 / 90 / 40), HPA < agent p = 0.057 (not significant) |
| Normal load: cost | 137.8 replica-min | 129.8 (−5.8%, permutation p = 0.014) |
| Normal load: correct provisioning | 72.9% | 85.0% |
| Stuck: recovery | never (0/4), 74.4% failed | 4/4, restart, 125 ± 39 s (120 / 90 / 180 / 110), 7.2% failed |
| Cpuhog: recovery | never (0/4), scaled to 2 pods (27.6 replica-min) | 4/4, restart, 142 ± 48 s (100 / 140 / 210 / 120; 16.2 replica-min) |
| Faults pooled | 0/8 | 8/8 (Fisher p = 0.00008) |

- **Battery:** the charger dropped 6 times at 100% charge; 4 normal-load runs touched battery, were relabelled
  `hpa-INVALID` / `llm-v15-INVALID` (each with `INVALID.txt`) and repeated 01:39 → 05:11
  (`archive/campaign_followup_2026-11-26.sh`). One of them (18:42) also had a host slowdown (an app playing audio) with
  the first UNSTABLE verdicts of v15 (4→5, a needless restart).
- **Agent decisions (valid runs):** 38 wake-ups, 36 actions (28 scale, 8 restart), all right at the first wake-up and STABLE;
  2 correct "No action taken" in ingress slowdowns; 0 re-wakes; 96 LLM calls, 2 retries, 0 fallback; agent median 5.1 s,
  max 103 s (the 180 / 210 s recoveries are the two runs with an LLM retry); root cause right in 8/8 faults; memory found a
  similar incident at 24/30 normal-load wake-ups.
- **The normal-load violation is not a finding for either method** (`archive/violation_split_v15.py` → `.md`): all of it came
  from 23:06 on 26/11, for both methods (the 2 daytime HPA runs and the round: 0 s), and all 4 valid agent runs fell in
  that period; the backend's own p95 never exceeded 0.25 s in a violating reading (ingress slowdowns, as on 1/11; but that
  p95 is handler time only, A37, so this holds only for the capacity-enough readings). Agent:
  60 s over capacity (scale-up at the band top, A31), 240 s within 60 s of a pod change, 150 s with enough pods (1 pod at
  36–46 rps, p95 0.37–0.42 s). HPA: 110 of 120 s within 60 s of a pod change. Cause not found (ingress-nginx steady, no
  steal, Low Power Mode off).
- 159 LLM calls from the 10:00 reset of 26/11 (invalid runs and `llm_ready` included).

**`campaign-v15-2026-11-23` (agent v15, 750m pods, 1-5 pods; ONE round, 1 run per scenario and method; 04:34 → 07:50,
AC power, code unchanged by sha256, smoke gate pass; tag `v15-round` = `f4bb82d`):**

| | HPA | Agent v15 |
|---|---|---|
| Normal load (1→2→3→4→5→3→2→1, 48 min): NFR violation | 0 s | 0 s |
| Normal load: cost | 138.2 replica-min | 129.7 (−6.2%, n = 1) |
| Normal load: correct provisioning | 73.4% | 86.0% |
| Stuck: recovery | never, 74.2% failed | 120 s, restart, 5.9% failed |
| Cpuhog: recovery | never, scaled to 2 pods (27.5 replica-min) | 100 s, restart (16.2 replica-min) |

- **Agent decisions:** 9 wake-ups, 9 actions (7 scale incl. 5→3, 2 restart), all right at the first wake-up and STABLE.
  - 23 LLM calls, 1 retry, 0 fallback; agent time median 3.2 s, max 12.2 s.
  - Root causes right in both faults.
- **Caveats:**
  - The round's `incident_log.csv` rows say "v14": `AGENT_VERSION` was fixed after the round.
  - `campaign_report.py` now reads the expected normal-load path from `k6/baseline.js`.

**`campaign-v14-2026-11-08` (agent v14):** 4 + 4 runs per scenario, 2026-11-08 13:16
→ 2026-11-09 01:08; one battery-touched agent run (18:24) relabelled `llm-v14-INVALID` and repeated 01:12–01:53
(`archive/campaign_followup_2026-11-08.sh`); all others on AC power.

| | HPA | Agent v14 |
|---|---|---|
| Normal load: NFR violation | 47.5 ± 41 s (0 / 50 / 40 / 100) | 27.5 ± 38 s (0 / 80 / 0 / 30), agent < HPA p = 0.24 (not significant) |
| Normal load: cost | 77.4 replica-min | 71.6 (−7.5%, permutation p = 0.014) |
| Normal load: correct provisioning | 75.0% | 88.2% |
| Stuck: recovery | never (0/4), 74.3% failed requests | 4/4, restart, 125 ± 17 s (110 / 150 / 120 / 120), 6.4% failed |
| Cpuhog: recovery | never (0/4), scaled to 2 pods (27.6 replica-min) | 4/4, restart, 102 ± 5 s (16.2 replica-min) |
| Faults pooled | 0/8 | 8/8 (Fisher p = 0.00008); all phase-2 campaigns: agent 41/42, HPA 0/44 |

- **v14 agent decisions:** 24 wake-ups, 24 actions (16 scale, 8 restart), all right at the first wake-up and verified
  STABLE at the first reading (+20 s after the rollout); 0 re-wakes, 0 false wakes, 0 guard refusals; 2 LLM calls per scale,
  4 per restart; 0 retries, 0 fallback, 2 fenced replies; agent time median 4.5 s, max 94 s (two Gemini calls of 37 and
  42 s). The root cause it wrote was right in 8/8 faults (DB pool exhaustion; the `rebuild-search-index` job), read from
  the grouped logs whose first line sat at the fault's time; no trace of "chaos". Memory found a same-action incident at
  12/12 normal-load wake-ups after the first run. One STABLE was marginal (2nd cpuhog: the new pod's first 20 s had p95
  0.30 s, score +0.03).
- **Where the normal-load violation comes from:** the agent's only around scale-ups (60 and 30 s at 1→2 in two runs,
  20 s at 2→3 in one): it wakes at 90–97 rps, where the single pod's 1 m p95 is 0.30–0.39 s, and the window keeps the queue for 20–40 s
  after the scale (A31's mechanism). The HPA's are short pod stalls, not its scaling: in all three episodes the handler p95
  stayed 0.07–0.09 s while the event-loop lag jumped to ~1 s and throttling rose (the one-machine slowdowns of 11-01); none
  happened in an agent run. So the violation difference is not a finding for either method.
- Against v12 (different day, not controlled): stuck 125 vs 138 s, cpuhog 102 vs 118 s, agent median 4.5 vs 11 s, retries
  0/24 vs 11/28 wake-ups, cost 71.6 vs 72.2, correct 88.2% vs 84.5%.
- **Audit of 2026-11-10** (`design_decisions.md` "Α34: έλεγχος μετά την καμπάνια"; the measured code stays tag
  `v14-campaign`): every number above recomputed from the CSVs; two bugs outside any measurement fixed (the rollback was
  not followed; battery time after midnight was not counted); three limits added to the notes:
  - the cpuhog log line stated its own diagnosis ("event loop blocked 600ms per iteration", copied verbatim in 2 of the
    4 root causes); closed on 2026-11-18 (below);
  - "correct provisioning" is judged against the capacity table the agent's bands come from, so it is not independent;
    cost is;
  - of the 5.8 replica-min saved, 2.0 (34%) come from scaling up ~1 min later than the HPA (at 94–103 / 169–179 rps
    with 1 m p95 0.30–0.39 s; the HPA at 70–80 / 150–162 rps with 0.19–0.25 s), the same thing that gives the 1→2
    violation, and 3.8 (66%) from scaling down 1–3 min sooner.
- **The two optional experiments, 2026-11-18** (`design_decisions.md` "Α34: τα δύο πειράματα";
  `archive/experiments_2026-11-18.sh`, 11:47 → 14:30, AC; 41 agent calls + ~20 `llm_ready`; labels `llm-v14-neutrallog` /
  `llm-v14-memtest`, outside any campaign; reports `cpuhog-neutral-log-2026-11-18.md`, `memory-tests-2026-11-18.md`):
  - **the cpuhog job's line no longer states the diagnosis** (`app.js`: ends at "(iteration N, expected 1)"; the campaign
    ran with the old line, tag `v14-campaign`). 2 cpuhog runs, memory off: restart at the first wake-up 2/2, STABLE at
    +20 s, recovery 110 / 110 s, right cause from the event-loop lag (0.98 / 1.27 s) and the "still running" job. One guard
    refusal (restart before the logs, run 2), the first of v14;
  - **memory on, stuck × 2:** the 2nd run did not find the 1st similar: errors 66.2% vs 50.8% = distance 17.1 (similar
    ≤ 0.42); the 7 v14 stuck wake-ups are ≥ 0.53 apart. The memory works for capacity, not for severe faults;
  - **memory on, normal load + cpuhog at 6:00 of k6 × 2:** run 1 = **the first live UNSTABLE of v14**: scale 1→2 (minimum 2
    from the trend) → "not improving" at +50 s → re-wake → "Your recent actions" show it → investigate → restart → STABLE
    (fault → STABLE 2:15). Run 2, same facts: investigated and restarted at once (1:23); then the 60 s cooldown held a real
    1→2 for 20 s. One wrong detail in a diagnosis text ("running for over 10 minutes"; it was 1.5 min).

**`campaign-2026-11-01` (agent v12; v13 changes only the detector's handling of a pod-count change, and replayed on this
campaign it wakes the agent at the same moments, A32):** 4 + 4 runs per scenario, 2026-11-01 19:07 → 2026-11-02 06:48,
all 24 on AC power, none invalid.

| | HPA | Agent v12 |
|---|---|---|
| Normal load: NFR violation | 27.5 ± 55 s (0 / 110 / 0 / 0) | 72.5 ± 71 s (70 / 170 / 50 / 0), HPA < agent p = 0.19 (not significant) |
| Normal load: cost | 76.4 replica-min | 72.2 (−5.5%, permutation p = 0.014) |
| Normal load: correct provisioning | 77.2% | 84.5% |
| Stuck: recovery | never (0/4), 74% failed requests | 4/4, restart, 138 ± 63 s (230 / 120 / 110 / 90), 8.5% failed |
| Cpuhog: recovery | never (0/4), scaled to 2 pods (27.8 replica-min) | 4/4, restart, 118 ± 21 s (16.2 replica-min) |
| Faults pooled | 0/8 | 8/8 (Fisher p = 0.00008); all phase-2 campaigns: agent 33/34, HPA 0/36 |

- **v12 agent decisions:** 28 wake-ups, 25 actions (16 scale, 9 restart), all verified STABLE (A31.1: no false UNSTABLE),
  right at the first wake-up in 12/12 runs; 0 re-wakes; memory found a same-action incident at 12/12 normal-load wake-ups
  after the first run. **One unnecessary restart** (normal load, 3 pods at 210 rps, during an ingress slowdown that was
  already ending; harmless: 0 errors) and **3 wake-ups answered "No action taken"** in such slowdowns (the pods' own p95
  0.07–0.10 s). Agent time median 11 s, max 185 s; retries in 11/28, fallback in 4.
- **Where the normal-load violation comes from (A31):** at the 1→2 step it starts *after* the scale, even with a 3.5 s
  agent: the agent acts at the anomaly boundary (87–105 rps; v11 98–114, v10 100–125), when the single pod is already at
  its limit (event-loop lag up to 0.74 s), and the 1-minute window keeps the requests queued around the change in the p95
  for a minute. The HPA scales at 69–87 rps and stays below 0.35 s (14/14 runs). A slow LLM matters at 2→3 (129 s → 120 s).
- **Ingress slowdowns (new in this campaign):** with the same load the ingress p95 rose to 0.31–0.45 s for 2–3 min and came
  back by itself, while the backend's handler p95 stayed 0.07 s (event-loop lag and CPU throttling rose). They gave the
  HPA its first normal-load violation (110 s) and the agent its unnecessary restart. Cause not found; most likely the one
  machine (8 cores all given to Docker, plus k6, ingress and the VS Code of the session). 3-pod plateau median p95 was
  elevated in 2/8 runs here, 1/11 on 28/10, 0/16 on 23 and 26/10.
- The cases v12 fixed (1 pod at 1–4 rps, the 17.8–19.4 rps hole) are not in the campaign scenarios; the campaign shows no
  regression (v11: cost 72.1, correct 83.9%, cpuhog 118 s). Different days, so not a controlled comparison.

**`campaign-2026-10-28` (agent v11):** 6 + 6 runs planned; the Gemini API was down 17:01–19:56 and the
user stopped the campaign at 34/36; one battery-touched agent run relabelled `llm-v11-INVALID`. Valid runs: HPA 6, agent 5
per scenario.

| | HPA | Agent v11 |
|---|---|---|
| Normal load: NFR violation | 0 s | 60 ± 40 s (110 / 0 / 70 / 70 / 50), HPA < agent p = 0.015 |
| Normal load: cost | 76.0 replica-min | 72.1 (−5.1%, permutation p = 0.002) |
| Normal load: correct provisioning | 78.8% | 83.9% |
| Stuck: recovery | never (0/6), 74% failed requests | 5/5, restart, 114 ± 5 s, 5.8% failed |
| Cpuhog: recovery | never (0/6), scaled to 2 pods (27.8 replica-min) | 5/5, restart, 118 ± 13 s (16.2 replica-min) |
| Faults pooled | 0/12 | 10/10 (Fisher p = 1.5e-6) |

- **v11 agent decisions:** 30 actions (20 scale, 10 restart), all right at the first wake-up and verified STABLE; 0 false
  wakes; 0 re-wakes; memory found a same-action incident at 16/16 normal-load wake-ups after the first run. Agent time
  median 19 s, max 150 s; retries in 12/30, fallback in 2.
- **Normal-load violation** still mostly follows the agent's time at the first scale-up (7 s → 0 s; 67–80 s → 50–110 s);
  one fast run had 70 s of marginal p95 (0.35–0.39 s) around the pod changes.

**`campaign-2026-10-26` (agent v10) and `campaign-2026-10-23` (agent v9)**, 4 + 4 runs per scenario, each against the HPA
in the same campaign:

| | HPA (v10 campaign) | Agent v10 | Agent v9 |
|---|---|---|---|
| Normal load: NFR violation | 0 s | 82.5 ± 75 s (130 / 160 / 0 / 40) | 108 ± 25 s |
| Normal load: cost | 76.1 replica-min | 72.3 (−5.0%, permutation p = 0.014) | 71.5 (HPA 76.3) |
| Normal load: correct provisioning | 78.5% | 81.6% | 83.3% |
| Stuck: recovery | never (0/4) | 4/4, restart, 165 ± 71 s | 4/4, 138 s |
| Cpuhog: recovery | never (0/4), scaled to 2 pods | 4/4, restart, 158 ± 57 s | 3/4, 113 s; the 4th lost to a stalled LLM provider |
| Faults pooled | 0/8 | 8/8 (Fisher p = 0.00008) | 7/8 |

- **v10 agent decisions:** 24 actions (16 scale, 8 restart), all right at the first wake-up and verified STABLE; 0 false
  wakes (v9: 1 of 25, correctly declined); 0 re-wakes.
- **The LLM provider sets the spread:** on the normal load the NFR violation follows the agent's time at the first
  scale-up (18 s → 0 s violation, 261 s → 160 s); the detector woke at the same point every run (481–491 s). In the faults,
  recovery minus the agent's time is 87–112 s (v9: 64–111 s). Retries in 19/24 wake-ups, fallback model in 7 (v9: 12/24,
  2): the provider was slower on 26/10 than on 23/10, so the v10 / v9 comparison is not controlled.
- **Why the agent has NFR violation on normal load:** it reacts at the anomaly boundary, plus LLM time. The HPA scales
  ahead with headroom and pays for it in cost. The difference is no longer significant for v10 (p = 0.071; v9 0.014).
- **Invalid runs:** two (charger dropped for 26 s and 43 s), relabelled `*-INVALID` and repeated after the campaign
  (`archive/campaign_followup_2026-10-26.sh`).
- **Limits:** LLM provider dependency, latency below 0.25 s invisible to the model (A28.1), no live UNSTABLE in a campaign
  (only in the v12 UNSTABLE test and once in v14's memory tests of 2026-11-18), shallow liveness by design, small n, one machine (v12: ingress slowdowns; the
  verification judges the state, not whether the action caused it, so the unnecessary restart was STABLE). Fixed in v12 (A31): v11 called 1 pod at 1–3.9 rps and at
  17.8–19.4 rps an anomaly, and its facts then suggested 3 pods (never reached in a measured run). v12's own: γ 0.1
  tolerates p95 up to ~0.33 s in the middle of the 1-pod band before it calls an anomaly; 1 pod at 1.000–1.002 rps is
  still marginally anomalous (the minimum is 1 there).

## Running
```bash
./deploy.sh                                   # recreates kind cluster "aiops-cluster" + everything
source .venv/bin/activate                     # Python 3.13; pip install -r requirements.txt
export GEMINI_API_KEY=...                     # the root .env is NOT auto-loaded by the Python code (run_experiment.sh reads it)
python 3-ai-agent/anomaly_detector.py --dry-run   # validate a model first: no agent calls
python 3-ai-agent/anomaly_detector.py         # live
k6 run 4-load-testing/k6/demo.js              # in another terminal
SCENARIO=stuck ./4-load-testing/run_experiment.sh llm     # one measured run
```
- Tests: `.venv/bin/python3 -m pytest 3-ai-agent/tests -q` (152 since A49: A48 removed 16 and added 1, A49 added 15
  in `test_v17.py` and `test_detector.py`; 153 at A42, incl. the A38 variants in `test_variants.py` and v16's svm-hpa (A39, A39.1, A39.3, A40): detector loop, post-change readings and the follow of a
  pod-count change, tools and guards, facts, the system prompt and the incident message, one code format, the deployment line and the log summary, the judgement of a change with its noise, the factorisation the range probes rely on, memory, CodeAgent replays; everything external mocked).
- Backend: `cd 2-target-app/software-backend && npm test` (Jest, 812; one checks that an injection leaves no log line).
- After changing the backend: `docker build -t aiops-backend:latest 2-target-app/software-backend/ && kind load docker-image aiops-backend:latest --name aiops-cluster && kubectl rollout restart deployment/aiops-backend-deployment`.

## Conventions / notes
- Comments and log messages mix Greek and English. That's fine; the user is Greek.
- Never read or print `.env` values (they hold HF / Gemini / OpenRouter keys).
- The code keeps only the final version. Removed things are recorded in `thesis_notes/removed_and_archived.md`, decisions
  in `design_decisions.md`.
- `thesis_notes/history/phase1/THESIS_SUMMARY_EN.md` holds the research framing of phase 1.

## Known issues / gotchas
- **The in-memory DB is per pod:** writes (reviews, favourites) are not shared between pods. They are kept few (10% of the
  mix), and this is a threat to validity.
- **Replica metric lag:** kube-state-metrics shows a scale a few seconds late, so the first reading after a change can
  show the old count.
- **Node keep-alive:** must stay above nginx's 60 s (`server.js`: 65 s), or nginx sends POSTs to closed connections (502).
- **Rate limiting** is disabled in the deployment (`AUTH_RATE_LIMIT_ENABLED=false`): k6 sends every login from one IP.
- **`/chaos/zombie`** (a non-blocking 10 s delay) is a leftover and is not used; use `stuck` / `cpuhog`.
- **Battery:** runs on battery are slower. `power.log` and `on_battery_s` flag them, and such runs are relabelled
  `*-INVALID` and repeated.
- **Host load** matters: keep only Docker and the terminal open during measurements.
