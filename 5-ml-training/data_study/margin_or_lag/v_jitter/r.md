# A47: the health model for 1–8 pods (declared before training)

Made by `train8.py`. v16's method (train_health_baseline.search) with the probe margins capped at the neighbouring bands; the rule is in design_decisions.md A47.

Table (safe at 0.25 s, rps): {1: 58.7, 2: 116.2, 3: 173.6, 4: 232.4, 5: 271.1, 6: 325.5, 7: 338.3, 8: 352.3}. Ramp lag (rps): {1: 9.4, 2: 10.5, 3: 12.9, 4: 15.9, 5: 15.0, 6: 19.9, 7: 12.2, 8: 18.4}.

## Probe margins (rps; A28's multiplicative margins in brackets)

| Pods | Data band | e_lo | e_hi | Above a | Waste w |
|---|---|---|---|---|---|
| 1 | 1.0–59.2 | 0.05 (0.05) | 3.0 (3.0) | 5.9 (5.9) | – |
| 2 | 32.0–119.9 | 1.60 (1.60) | 6.0 (6.0) | 12.0 (12.0) | 6.4 (6.4) |
| 3 | 87.4–175.1 | 4.37 (4.37) | 8.8 (8.8) | 17.5 (17.5) | 17.5 (17.5) |
| 4 | 139.6–237.6 | 6.98 (6.98) | 11.9 (11.9) | 21.1 (23.8) | 27.9 (27.9) |
| 5 | 199.3–272.3 | 9.97 (9.97) | 13.6 (13.6) | 27.2 (27.2) | 39.9 (39.9) |
| 6 | 236.9–323.1 | 11.85 (11.85) | 16.2 (16.2) | 32.3 (32.3) | 27.7 (47.4) |

## Pass 1

Bottoms: {1: 1.0, 2: 29.4, 3: 86.8, 4: 144.2, 5: 203.1, 6: 241.8}. Training readings per count: {1: 277, 2: 205, 3: 173, 4: 142, 5: 119, 6: 83}.

Chosen γ 0.14: probe failures 1 ['1p HEALTHY across the band 1.1-56.2 rps'], monotone True, held-out (up ↔ down) wakes 2 (35 flagged), margin / noise -0.19, 26 support vectors.

| Pods | Model band (rps) |
|---|---|
| 1 | 1–55.3 |
| 2 | 33.2–115.4 |
| 3 | 87.8–176.7 |
| 4 | 143.1–228.8 |
| 5 | 200–271.1 |
| 6 | 238.8–310.9 |

| Step | Model deadband | Ramp lag (need) | ≥ |
|---|---|---|---|
| 1|2 | 22.1 | 10.5 | ✓ |
| 2|3 | 27.6 | 12.9 | ✓ |
| 3|4 | 33.6 | 15.9 | ✓ |
| 4|5 | 28.8 | 15.9 | ✓ |
| 5|6 | 32.3 | 19.9 | ✓ |

N and N+2 both healthy: none (allowed: 6&8).

Every γ of the grid:

| γ | Probe failures | Monotone | Held-out wakes | Margin / noise | First failures |
|---|---|---|---|---|---|
| 0.14 | 1 | True | 2 | -0.19 | 1p HEALTHY across the band 1.1-56.2 rps |
| 0.2 | 1 | True | 2 | -0.209 | 1p HEALTHY across the band 1.1-56.2 rps |
| 0.13 | 1 | True | 2 | -0.241 | 1p HEALTHY across the band 1.1-56.2 rps |
| 0.11 | 1 | True | 2 | -0.246 | 1p HEALTHY across the band 1.1-56.2 rps |
| 0.12 | 1 | True | 2 | -0.248 | 1p HEALTHY across the band 1.1-56.2 rps |
| 0.18 | 2 | True | 2 | -0.178 | 1p HEALTHY across the band 1.1-56.2 rps; 1p ONE healthy interval (no hole, no island) |
| 0.16 | 2 | True | 2 | -0.183 | 1p HEALTHY across the band 1.1-56.2 rps; 1p ONE healthy interval (no hole, no island) |
| 0.15 | 2 | True | 2 | -0.185 | 1p HEALTHY across the band 1.1-56.2 rps; 1p ONE healthy interval (no hole, no island) |
| 0.5 | 2 | True | 5 | -0.156 | 1p HEALTHY across the band 1.1-56.2 rps; 1p ONE healthy interval (no hole, no island) |
| 0.1 | 3 | True | 2 | -0.439 | 1p HEALTHY across the band 1.1-56.2 rps; 1p NFR p95 0.35s at every load; 1p NFR 1% errors at every load |
| 1.0 | 3 | True | 11 | -0.008 | 1p HEALTHY across the band 1.1-56.2 rps; 1p ONE healthy interval (no hole, no island); 1p IDLE 1.05-4 rps |

## Held-out across collections (train on the other two, wakes = 3 flagged readings in a row)

| Collection | Wakes | Flagged / readings |
|---|---|---|
| 1 | 0 | 5/326 |
| 2 | 2 | 12/339 |
| 3 | 0 | 7/334 |

## Each collection alone

| Collection | γ | Probe failures | Bands (rps) |
|---|---|---|---|
| 1 | 0.13 | 1 ['1p IDLE 1.05-4 rps'] | 1.4–59.3 / 34.6–114.8 / 89.6–171.8 / 139.6–228.2 / 199–272.5 / 237–313.2 |
| 2 | 0.14 | 0  | 1–56.6 / 33.2–116.6 / 88.7–177.5 / 143.9–227.6 / 199–271.8 / 240.7–303.1 |
| 3 | 0.13 | 0  | 1–55.3 / 32.4–115.1 / 86.9–180.3 / 144.6–232.3 / 200–269 / 244.3–327.9 |

Model criteria (probes + monotone): FAIL; saved: False.

