# Memory and the first decision: eval_llm_20261127_2120, wake-up at 21:29:51 (A38, 5)

Live, this wake-up did: ['scale 1->2'].

The memory section it saw:

```
No similar past incident: the closest verified one (distance 1.2; similar means up to 0.37) is a different situation, so its action does not carry over to this one; decide from the current reading. For reference only:
- 2026-11-27 20:37 (distance 1.2): 1 pod(s), 46.8 rps (46.8/pod), p95 2.40 s, errors 7.3%; score -10.41: p95 latency 2.40 s is above the safe level 0.25 s (objective 0.35 s); 7.3% of requests fail (5xx); safe level 0.1% (objective 1%). Action: scale 1->2 (verification: UNSTABLE: worse (score -4.98 -> -5.18 in 10 s)) then restart (verification: STABLE), verified STABLE in 35 s. Diagnosis then: Root cause: Pod aiops-backend-deployment-795fc986dd-tz925 was in a bad state due to a stuck 'rebuild-search-index' job, evidenced by extreme CPU throttling, high event-loop lag, and logs confirming the job was still running after 13s. Action: Performed a rolling restart of the deployment to clear the stuck process.
```

| Memory section | observe | scale 2 |
|---|---|---|
| as recorded | 0 | 5 |
| memory disabled | 0 | 5 |
| as similar | 3 | 2 |
