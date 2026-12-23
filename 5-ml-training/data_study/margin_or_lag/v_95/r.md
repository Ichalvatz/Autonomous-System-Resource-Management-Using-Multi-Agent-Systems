# A47: the health model for 1–8 pods (declared before training)

Made by `train8.py`. v16's method (train_health_baseline.search) with the probe margins capped at the neighbouring bands; the rule is in design_decisions.md A47.

Table (safe at 0.25 s, rps): {1: 55.8, 2: 110.4, 3: 164.9, 4: 220.8, 5: 257.5, 6: 309.2, 7: 321.4, 8: 334.7}. Ramp lag (rps): {1: 9.4, 2: 10.5, 3: 12.9, 4: 15.9, 5: 15.0, 6: 19.9, 7: 12.2, 8: 18.4}.

## Probe margins (rps; A28's multiplicative margins in brackets)

| Pods | Data band | e_lo | e_hi | Above a | Waste w |
|---|---|---|---|---|---|
| 1 | 1.0–55.3 | 0.05 (0.05) | 2.8 (2.8) | 5.5 (5.5) | – |
| 2 | 33.5–110.3 | 1.68 (1.68) | 5.5 (5.5) | 11.0 (11.0) | 6.7 (6.7) |
| 3 | 86.3–164.8 | 4.32 (4.32) | 8.2 (8.2) | 16.5 (16.5) | 17.3 (17.3) |
| 4 | 137.2–220.3 | 6.86 (6.86) | 11.0 (11.0) | 22.0 (22.0) | 27.4 (27.4) |
| 5 | 192.9–256.9 | 9.65 (9.65) | 12.8 (12.8) | 25.7 (25.7) | 38.6 (38.6) |
| 6 | 229.6–308.2 | 11.48 (11.48) | 15.4 (15.4) | 30.8 (30.8) | 27.0 (45.9) |

## Pass 1

Bottoms: {1: 1.0, 2: 27.9, 3: 82.5, 4: 137.0, 5: 192.9, 6: 229.6}. Training readings per count: {1: 272, 2: 193, 3: 160, 4: 143, 5: 114, 6: 100}.

Chosen γ 0.13: probe failures 0 [], monotone True, held-out (up ↔ down) wakes 1 (26 flagged), margin / noise 0.292, 26 support vectors.

| Pods | Model band (rps) |
|---|---|
| 1 | 1–53.8 |
| 2 | 34.3–109.7 |
| 3 | 86.4–164.1 |
| 4 | 138.9–219.7 |
| 5 | 193–255.1 |
| 6 | 229.9–307.7 |

| Step | Model deadband | Ramp lag (need) | ≥ |
|---|---|---|---|
| 1|2 | 19.5 | 10.5 | ✓ |
| 2|3 | 23.3 | 12.9 | ✓ |
| 3|4 | 25.2 | 15.9 | ✓ |
| 4|5 | 26.7 | 15.9 | ✓ |
| 5|6 | 25.2 | 19.9 | ✓ |

N and N+2 both healthy: none (allowed: 6&8).

Every γ of the grid:

| γ | Probe failures | Monotone | Held-out wakes | Margin / noise | First failures |
|---|---|---|---|---|---|
| 0.13 | 0 | True | 1 | 0.292 |  |
| 0.18 | 0 | True | 1 | 0.015 |  |
| 0.15 | 0 | True | 2 | 0.353 |  |
| 0.14 | 0 | True | 2 | 0.337 |  |
| 0.12 | 0 | True | 2 | 0.216 |  |
| 0.11 | 0 | True | 2 | 0.184 |  |
| 0.2 | 0 | True | 2 | 0.005 |  |
| 0.16 | 2 | True | 2 | -0.025 | 1p HEALTHY across the band 1.1-52.6 rps; 1p ONE healthy interval (no hole, no island) |
| 0.1 | 2 | True | 2 | -1.017 | 1p NFR p95 0.35s at every load; 1p NFR 1% errors at every load |
| 0.5 | 2 | True | 8 | -0.016 | 1p HEALTHY across the band 1.1-52.6 rps; 1p ONE healthy interval (no hole, no island) |
| 1.0 | 3 | True | 8 | -0.009 | 1p HEALTHY across the band 1.1-52.6 rps; 1p ONE healthy interval (no hole, no island); 1p IDLE 1.05-4 rps |

## Held-out across collections (train on the other two, wakes = 3 flagged readings in a row)

| Collection | Wakes | Flagged / readings |
|---|---|---|
| 1 | 0 | 5/322 |
| 2 | 2 | 13/330 |
| 3 | 0 | 6/330 |

## Each collection alone

| Collection | γ | Probe failures | Bands (rps) |
|---|---|---|---|
| 1 | 0.12 | 1 ['1p IDLE 1.05-4 rps'] | 1.5–52.7 / 34.7–109.7 / 87.3–161.7 / 141–219.7 / 194–253.2 / 230.5–308.5 |
| 2 | 0.13 | 0  | 1–55.3 / 34.4–109.1 / 86.7–163.7 / 137.8–219.7 / 193.5–257.1 / 229.9–301.6 |
| 3 | 0.11 | 0  | 1–53.8 / 33.6–110 / 86.7–164.1 / 136.8–220.8 / 194.5–254.5 / 231.1–308.5 |

Model criteria (probes + monotone): PASS; saved: True.

