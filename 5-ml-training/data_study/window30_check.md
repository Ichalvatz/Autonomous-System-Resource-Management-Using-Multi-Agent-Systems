# A 30 s window instead of 1 minute: what it would change (13/12)

Made by `window30_check.py` from Prometheus (the same moments as the recorded readings, recomputed with a 30 s window). No load, no LLM call. Prometheus scrapes every 10 s: a 30 s window holds 3 samples.

## A. The ramp lag (6–8 pod healthy collections of 13/12)

Check: the recomputed 1 m throughput differs from the recorded one by at most 6.28 rps.

| Pods | Ramp lag, 1 m | Ramp lag, 30 s |
|---|---|---|
| 6 | 19.9 | 12.5 |
| 7 | 12.7 | 8.6 |
| 8 | 18.6 | 10.9 |

## B. Steady load: the slow ladders of 10–13/12 (every AC step, 1–8 pods)

Step start = recorded end − 88 s (median gap of the recomputed 1 m p95 at +89 s: 0.0 ms).

On steps whose three 1 m readings all stayed ≤ 0.25 s, the share of 30 s readings above 0.25 s and above 0.35 s:

| Pods | Steps | 30 s readings > 0.25 s | 30 s readings > 0.35 s | Median 30 s / 1 m p95 | 95th pct 30 s / 1 m | Throughput − k6 rate, 95th pct |.|, 1 m / 30 s (rps) |
|---|---|---|---|---|---|---|
| 1 | 66 | 8.1% | 0.5% | 0.98 | 1.29 | 0.3 / 0.6 |
| 2 | 16 | 16.7% | 0.0% | 0.99 | 1.31 | 0.5 / 1.2 |
| 3 | 24 | 6.9% | 0.0% | 0.97 | 1.23 | 0.7 / 1.1 |
| 4 | 29 | 8.0% | 0.0% | 1.00 | 1.18 | 1.1 / 1.6 |
| 5 | 31 | 2.2% | 0.0% | 1.01 | 1.19 | 1.0 / 1.9 |
| 6 | 32 | 3.1% | 0.0% | 0.99 | 1.17 | 0.9 / 1.6 |
| 7 | 35 | 4.8% | 0.0% | 1.01 | 1.18 | 1.0 / 1.6 |
| 8 | 29 | 2.3% | 0.0% | 1.00 | 1.19 | 1.4 / 1.8 |

A44's curves with each window (A = 50% point of «a reading above 0.25 s»; S, C = 5% / 50% points of «a reading breaks the NFR»):

| Pods | A 1 m | A 30 s | S 1 m | S 30 s | C 1 m | C 30 s | Step A 30 s | Ramp lag 30 s | Step ≥ lag |
|---|---|---|---|---|---|---|---|---|---|
| 1 | 59.8 | 58.5 | 56.6 | 55.0 | 67.1 | 66.9 | – | – | – |
| 2 | 113.9 | 110.3 | 118.9 | 104.2 | 133.2 | 128.3 | +51.8 | – | – |
| 3 | 173.9 | 168.6 | 185.9 | 169.5 | 200.6 | 193.9 | +58.3 | – | – |
| 4 | 232.5 | 227.4 | 239.3 | 226.1 | 258.3 | 249.7 | +58.8 | – | – |
| 5 | 277.2 | 273.2 | 271.4 | 281.5 | 297.6 | 299.4 | +45.8 | – | – |
| 6 | 325.5 | 318.4 | 334.0 | 327.0 | 344.2 | 337.2 | +45.2 | 12.5 | yes |
| 7 | 338.3 | 328.7 | 347.9 | 344.2 | 367.0 | 362.2 | +10.3 | 8.6 | yes |
| 8 | 352.3 | 347.1 | 368.4 | 354.1 | 393.9 | 388.7 | +18.4 | 10.9 | yes |

## C. The v16.1 campaign (6–7/12): the same runs read with each window

| Scenario | Method | Runs | NFR violation 1 m (s) | NFR violation 30 s (s) | Above 0.25 s, 1 m (s) | Above 0.25 s, 30 s (s) | Fault → first breach, 1 m (s) | 30 s (s) |
|---|---|---|---|---|---|---|---|---|
| baseline | hpa | 3 | 100 / 20 / 0 | 100 / 60 / 30 | 180 / 160 / 80 | 150 / 160 / 130 | – | – |
| baseline | llm-v16.1 | 3 | 0 / 0 / 0 | 0 / 10 / 0 | 20 / 40 / 80 | 80 / 70 / 110 | – | – |
| cpuhog | hpa | 4 | 720 / 720 / 710 / 720 | 720 / 720 / 710 / 720 | 720 / 720 / 710 / 720 | 720 / 720 / 710 / 720 | 10 / 10 / 20 / 10 | 10 / 10 / 20 / 10 |
| cpuhog | llm-v16.1 | 4 | 80 / 200 / 90 / 100 | 60 / 170 / 60 / 80 | 90 / 200 / 90 / 110 | 60 / 170 / 60 / 80 | 20 / 20 / 10 / 20 | 10 / 20 / 10 / 10 |
| mixshift | hpa | 4 | 60 / 50 / 80 / 70 | 40 / 20 / 50 / 40 | 70 / 50 / 100 / 70 | 70 / 40 / 100 / 60 | 30 / 20 / 20 / 20 | 20 / 20 / 20 / 20 |
| mixshift | llm-v16.1 | 4 | 130 / 200 / 250 / 190 | 110 / 170 / 260 / 140 | 190 / 230 / 410 / 220 | 180 / 270 / 310 / 240 | 20 / 30 / 20 / 20 | 20 / 30 / 10 / 20 |
| stuck | hpa | 4 | 720 / 720 / 710 / 710 | 720 / 720 / 710 / 710 | 60 / 60 / 60 / 60 | 30 / 30 / 30 / 30 | 10 / 10 / 20 / 20 | 10 / 10 / 20 / 20 |
| stuck | llm-v16.1 | 4 | 90 / 90 / 90 / 90 | 60 / 60 / 60 / 60 | 60 / 60 / 60 / 60 | 30 / 30 / 30 / 30 | 20 / 20 / 20 / 10 | 20 / 20 / 20 / 10 |

