# A51.17: the health model for 1–6 pods (trial)

Made by `train6.py` with train8.py's method. v16's method (train_health_baseline.search) with the probe margins capped at the neighbouring bands; the rule is in design_decisions.md A47.

Table (safe at 0.25 s, rps): {1: 58.7, 2: 116.2, 3: 173.6, 4: 232.4, 5: 271.1, 6: 325.5, 7: 338.3, 8: 352.3}. Ramp lag (rps): {1: 9.4, 2: 10.5, 3: 12.9, 4: 15.9, 5: 15.0, 6: 19.9, 7: 12.2, 8: 18.4}.

## Probe margins (rps; A28's multiplicative margins in brackets)

| Pods | Data band | e_lo | e_hi | Above a | Waste w |
|---|---|---|---|---|---|
| 1 | 1.0–58.1 | 0.05 (0.05) | 2.9 (2.9) | 5.8 (5.8) | – |
| 2 | 33.5–115.7 | 1.68 (1.68) | 5.8 (5.8) | 11.6 (11.6) | 6.7 (6.7) |
| 3 | 89.2–173.6 | 4.46 (4.46) | 8.7 (8.7) | 17.4 (17.4) | 17.8 (17.8) |
| 4 | 145.5–228.4 | 7.27 (7.27) | 11.4 (11.4) | 22.8 (22.8) | 29.1 (29.1) |
| 5 | 203.4–270.6 | 10.17 (10.17) | 13.5 (13.5) | 27.1 (27.1) | 40.7 (40.7) |
| 6 | 241.9–314.0 | 12.09 (12.09) | 15.7 (15.7) | 31.4 (31.4) | 28.3 (48.4) |

## Pass 1

Bottoms: {1: 1.0, 2: 29.4, 3: 86.8, 4: 144.2, 5: 203.1, 6: 241.8}. Training readings per count: {1: 277, 2: 205, 3: 173, 4: 142, 5: 119, 6: 83}.

Chosen γ 0.13: probe failures 0 [], monotone True, held-out (up ↔ down) wakes 3 (33 flagged), margin / noise 0.202, 26 support vectors.

| Pods | Model band (rps) |
|---|---|
| 1 | 1–56.9 |
| 2 | 34.3–115.4 |
| 3 | 89.3–172.7 |
| 4 | 145.7–228.2 |
| 5 | 204.1–270.4 |
| 6 | 245.6–311.7 |

| Step | Model deadband | Ramp lag (need) | ≥ |
|---|---|---|---|
| 1|2 | 22.6 | 10.5 | ✓ |
| 2|3 | 26.1 | 12.9 | ✓ |
| 3|4 | 27 | 15.9 | ✓ |
| 4|5 | 24.1 | 15.9 | ✓ |
| 5|6 | 24.8 | 19.9 | ✓ |

N and N+2 both healthy: none (allowed: 6&8).

Every γ of the grid:

| γ | Probe failures | Monotone | Held-out wakes | Margin / noise | First failures |
|---|---|---|---|---|---|
| 0.13 | 0 | True | 3 | 0.202 |  |
| 0.12 | 0 | True | 3 | 0.167 |  |
| 0.11 | 0 | True | 3 | 0.152 |  |
| 0.16 | 0 | True | 3 | 0.015 |  |
| 0.15 | 0 | True | 3 | 0.002 |  |
| 0.14 | 0 | True | 4 | 0.225 |  |
| 0.2 | 2 | True | 3 | -0.005 | 1p HEALTHY across the band 1.1-55.2 rps; 1p ONE healthy interval (no hole, no island) |
| 0.18 | 2 | True | 3 | -0.012 | 1p HEALTHY across the band 1.1-55.2 rps; 1p ONE healthy interval (no hole, no island) |
| 0.1 | 2 | True | 3 | -0.636 | 1p NFR p95 0.35s at every load; 1p NFR 1% errors at every load |
| 1.0 | 2 | True | 8 | -0.011 | 1p HEALTHY across the band 1.1-55.2 rps; 1p ONE healthy interval (no hole, no island) |
| 0.5 | 2 | True | 9 | -0.011 | 1p HEALTHY across the band 1.1-55.2 rps; 1p ONE healthy interval (no hole, no island) |

## Held-out across collections (train on the other two, wakes = 3 flagged readings in a row)

| Collection | Wakes | Flagged / readings |
|---|---|---|
| 1 | 0 | 2/326 |
| 2 | 2 | 15/339 |
| 3 | 0 | 8/334 |

## Each collection alone

| Collection | γ | Probe failures | Bands (rps) |
|---|---|---|---|
| 1 | 0.13 | 1 ['1p IDLE 1.05-4 rps'] | 1.5–56.9 / 34.8–115.4 / 90.7–173.1 / 146.4–224.7 / 203.6–267 / 245.6–310.1 |
| 2 | 0.14 | 0  | 1–58.1 / 34.4–115.4 / 89.3–170.5 / 146.1–227 / 203.1–271.1 / 243.1–310.1 |
| 3 | 0.11 | 0  | 1–58.1 / 33.8–115.1 / 89.3–173.1 / 145.3–228.2 / 202.6–267 / 243.7–314.8 |

Model criteria (probes + monotone): PASS; saved: True.

