# The latency-load curve: checks after the data (not part of A44's declared rule)

Made by `latency_curve.py --posthoc` from the same runs (`latency_curve/run{1,2,3}.csv`, AC only).

## 1. What sets p

p = 0.860. The first steps that break the NFR at a higher p:

- rep 1, 1 pod(s): 57.7 rps = 86.3% of C'(N) (84% of v15's), ingress 0.296 / 0.313 / 0.367 s, k6 0.348 s, step 7 after fresh pods

## 2. How often a step breaks the NFR (any of its three ingress readings), by share of C'(N)

| Share of C'(N) | Steps | Broke the NFR | Share broken | Median p95 (+89) |
|---|---|---|---|---|
| 0%–70% | 24 | 0 | 0% | 0.120 |
| 70%–80% | 42 | 0 | 0% | 0.173 |
| 80%–85% | 30 | 0 | 0% | 0.209 |
| 85%–90% | 39 | 2 | 5% | 0.239 |
| 90%–95% | 39 | 5 | 13% | 0.260 |
| 95%–100% | 36 | 13 | 36% | 0.298 |
| 100%–105% | 34 | 27 | 79% | 0.378 |
| 105%–110% | 31 | 28 | 90% | 0.413 |
| 110%–130% | 75 | 74 | 99% | 0.703 |

## 3. Steps below 80% of capacity with a p95 above 0.28–0.30 s (the fresh-pod question)

1 of 66 steps below 80%:

- rep 2, 2 pod(s), 77% of C'(N), step 2 after fresh pods: ingress 0.296 / 0.261 / 0.342 s

## 4. The same rule for other objectives

| NFR | C'(N) for 1–5 pods (rps) | p | p95 at p × C'(N), median (range) | as a share of the NFR |
|---|---|---|---|---|
| 0.3 s | 62.3 / 110.1 / 182.6 / 254.0 / 302.4 | 0.895 | 0.217 (0.159–0.341) | 72% |
| 0.35 s | 66.9 / 128.0 / 206.6 / 264.2 / 304.4 | 0.860 | 0.235 (0.174–0.356) | 67% |
| 0.4 s | 68.7 / 138.4 / 206.6 / 274.5 / 308.4 | 0.895 | 0.280 (0.194–0.431) | 70% |
| 0.5 s | 72.4 / 138.4 / 219.9 / 293.4 / 310.5 | 0.925 | 0.312 (0.231–0.851) | 62% |
