# A47: the health model for 1–8 pods (declared before training)

Made by `train8.py`. v16's method (train_health_baseline.search) with the probe margins capped at the neighbouring bands; the rule is in design_decisions.md A47.

Table (safe at 0.25 s, rps): {1: 52.8, 2: 104.6, 3: 156.2, 4: 209.2, 5: 244.0, 6: 292.9, 7: 304.5, 8: 317.1}. Ramp lag (rps): {1: 9.4, 2: 10.5, 3: 12.9, 4: 15.9, 5: 15.0, 6: 19.9, 7: 12.2, 8: 18.4}.

## Probe margins (rps; A28's multiplicative margins in brackets)

| Pods | Data band | e_lo | e_hi | Above a | Waste w |
|---|---|---|---|---|---|
| 1 | 1.0–52.7 | 0.05 (0.05) | 2.6 (2.6) | 5.3 (5.3) | – |
| 2 | 33.5–104.4 | 1.68 (1.68) | 5.2 (5.2) | 10.4 (10.4) | 6.7 (6.7) |
| 3 | 86.3–156.2 | 4.32 (4.32) | 7.8 (7.8) | 15.6 (15.6) | 17.3 (17.3) |
| 4 | 129.8–208.0 | 6.49 (6.49) | 10.4 (10.4) | 20.8 (20.8) | 26.0 (26.0) |
| 5 | 183.4–243.8 | 9.17 (9.17) | 12.2 (12.2) | 24.4 (24.4) | 36.7 (36.7) |
| 6 | 217.9–292.4 | 10.90 (10.90) | 14.6 (14.6) | 29.2 (29.2) | 25.4 (43.6) |

## Pass 1

Bottoms: {1: 1.0, 2: 26.4, 3: 78.2, 4: 129.8, 5: 182.8, 6: 217.6}. Training readings per count: {1: 267, 2: 180, 3: 144, 4: 136, 5: 108, 6: 102}.

Chosen γ 0.15: probe failures 0 [], monotone True, held-out (up ↔ down) wakes 0 (24 flagged), margin / noise 0.361, 26 support vectors.

| Pods | Model band (rps) |
|---|---|
| 1 | 1–51.9 |
| 2 | 34.3–103.5 |
| 3 | 86.4–155.6 |
| 4 | 130.7–206.7 |
| 5 | 183.5–243.7 |
| 6 | 218.6–291 |

| Step | Model deadband | Ramp lag (need) | ≥ |
|---|---|---|---|
| 1|2 | 17.6 | 10.5 | ✓ |
| 2|3 | 17.1 | 12.9 | ✓ |
| 3|4 | 24.9 | 15.9 | ✓ |
| 4|5 | 23.2 | 15.9 | ✓ |
| 5|6 | 25.1 | 19.9 | ✓ |

N and N+2 both healthy: none (allowed: 6&8).

Every γ of the grid:

| γ | Probe failures | Monotone | Held-out wakes | Margin / noise | First failures |
|---|---|---|---|---|---|
| 0.15 | 0 | True | 0 | 0.361 |  |
| 0.14 | 0 | True | 0 | 0.306 |  |
| 0.13 | 0 | True | 0 | 0.266 |  |
| 0.12 | 0 | True | 0 | 0.221 |  |
| 0.11 | 0 | True | 0 | 0.165 |  |
| 0.2 | 2 | True | 0 | -0.024 | 1p HEALTHY across the band 1.1-50.1 rps; 1p ONE healthy interval (no hole, no island) |
| 0.18 | 2 | True | 0 | -0.032 | 1p HEALTHY across the band 1.1-50.1 rps; 1p ONE healthy interval (no hole, no island) |
| 0.16 | 2 | True | 0 | -0.033 | 1p HEALTHY across the band 1.1-50.1 rps; 1p ONE healthy interval (no hole, no island) |
| 0.1 | 2 | True | 0 | -1.424 | 1p NFR p95 0.35s at every load; 1p NFR 1% errors at every load |
| 0.5 | 2 | True | 6 | -0.007 | 1p HEALTHY across the band 1.1-50.1 rps; 1p ONE healthy interval (no hole, no island) |
| 1.0 | 3 | True | 12 | -0.021 | 1p HEALTHY across the band 1.1-50.1 rps; 1p ONE healthy interval (no hole, no island); 1p IDLE 1.05-4 rps |

## Held-out across collections (train on the other two, wakes = 3 flagged readings in a row)

| Collection | Wakes | Flagged / readings |
|---|---|---|
| 1 | 0 | 4/310 |
| 2 | 2 | 9/314 |
| 3 | 0 | 7/313 |

## Each collection alone

| Collection | γ | Probe failures | Bands (rps) |
|---|---|---|---|
| 1 | 0.12 | 1 ['1p IDLE 1.05-4 rps'] | 1.5–52.6 / 34.9–101.1 / 86.9–155.2 / 132.3–207.8 / 184–240.7 / 216.4–294.8 |
| 2 | 0.14 | 0  | 1–52.1 / 34.4–103.2 / 86.9–152.9 / 129.3–208.8 / 186.8–241.3 / 220.2–291.8 |
| 3 | 0.14 | 0  | 1–52.5 / 33.5–104.5 / 86.9–155.2 / 130.3–206.7 / 182.6–244.3 / 218–289.6 |

Model criteria (probes + monotone): PASS; saved: True.

