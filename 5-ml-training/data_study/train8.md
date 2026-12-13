# A47: the health model for 1–8 pods (declared before training)

Made by `train8.py`. v16's method (train_health_baseline.search) with the probe margins capped at the neighbouring bands; the rule is in design_decisions.md A47.

Table (safe at 0.25 s, rps): {1: 58.7, 2: 116.2, 3: 173.6, 4: 232.4, 5: 271.1, 6: 325.5, 7: 338.3, 8: 352.3}. Ramp lag (rps): {1: 9.4, 2: 10.5, 3: 12.9, 4: 15.9, 5: 15.0, 6: 19.9, 7: 12.2, 8: 18.4}.

## Probe margins (rps; A28's multiplicative margins in brackets)

| Pods | Data band | e_lo | e_hi | Above a | Waste w |
|---|---|---|---|---|---|
| 1 | 1.0–58.1 | 0.05 (0.05) | 2.9 (2.9) | 5.8 (5.8) | – |
| 2 | 33.5–115.7 | 1.68 (1.68) | 5.8 (5.8) | 11.6 (11.6) | 6.7 (6.7) |
| 3 | 89.2–173.6 | 4.46 (4.46) | 8.7 (8.7) | 17.4 (17.4) | 17.8 (17.8) |
| 4 | 145.5–228.4 | 7.27 (7.27) | 11.4 (11.4) | 22.8 (22.8) | 29.1 (29.1) |
| 5 | 203.4–270.6 | 10.17 (10.17) | 13.5 (13.5) | 27.1 (27.1) | 40.7 (40.7) |
| 6 | 241.9–314.0 | 12.09 (12.09) | 15.7 (15.7) | 10.0 (31.4) | 28.3 (48.4) |
| 7 | 294.7–333.7 | 9.75 (14.73) | 9.7 (16.7) | 5.1 (33.4) | 40.7 (58.9) |
| 8 | 314.2–347.0 | 8.19 (15.71) | 8.2 (17.3) | 34.7 (34.7) | 9.7 (62.8) |

## Pass 1

Bottoms: {1: 1.0, 2: 29.4, 3: 86.8, 4: 144.2, 5: 203.1, 6: 241.8, 7: 294.1, 8: 313.8}. Training readings per count: {1: 277, 2: 205, 3: 173, 4: 142, 5: 119, 6: 83, 7: 69, 8: 41}.

Chosen γ 0.14: probe failures 0 [], monotone True, held-out (up ↔ down) wakes 3 (42 flagged), margin / noise 0.018, 34 support vectors.

| Pods | Model band (rps) |
|---|---|
| 1 | 1–56.9 |
| 2 | 34.4–115.4 |
| 3 | 89.6–172.7 |
| 4 | 146.1–227.6 |
| 5 | 203.1–271.1 |
| 6 | 245.6–310.1 |
| 7 | 292.5–335.4 |
| 8 | 314.8–340.6 |

| Step | Model deadband | Ramp lag (need) | ≥ |
|---|---|---|---|
| 1|2 | 22.5 | 10.5 | ✓ |
| 2|3 | 25.8 | 12.9 | ✓ |
| 3|4 | 26.6 | 15.9 | ✓ |
| 4|5 | 24.5 | 15.9 | ✓ |
| 5|6 | 25.5 | 19.9 | ✓ |
| 6|7 | 17.6 | 19.9 | ✗ |
| 7|8 | 20.6 | 18.4 | ✓ |

N and N+2 both healthy: none (allowed: 6&8).

Every γ of the grid:

| γ | Probe failures | Monotone | Held-out wakes | Margin / noise | First failures |
|---|---|---|---|---|---|
| 0.14 | 0 | True | 3 | 0.018 |  |
| 0.11 | 0 | True | 8 | 0.029 |  |
| 0.15 | 2 | True | 4 | -0.004 | 1p HEALTHY across the band 1.1-55.2 rps; 1p ONE healthy interval (no hole, no island) |
| 0.13 | 2 | True | 4 | -0.009 | 8p AFTER scale-up from 7 (331.2-338.8 rps); 8p HEALTHY across the band 322.4-338.8 rps |
| 0.16 | 2 | True | 4 | -0.01 | 1p HEALTHY across the band 1.1-55.2 rps; 1p ONE healthy interval (no hole, no island) |
| 0.2 | 2 | True | 4 | -0.028 | 1p HEALTHY across the band 1.1-55.2 rps; 1p ONE healthy interval (no hole, no island) |
| 0.1 | 2 | True | 4 | -0.58 | 1p NFR p95 0.35s at every load; 1p NFR 1% errors at every load |
| 0.12 | 2 | True | 6 | -0.006 | 8p AFTER scale-up from 7 (332.0-338.8 rps); 8p HEALTHY across the band 322.4-338.8 rps |
| 0.5 | 2 | True | 8 | -0.013 | 1p HEALTHY across the band 1.1-55.2 rps; 1p ONE healthy interval (no hole, no island) |
| 1.0 | 3 | True | 11 | -0.016 | 1p HEALTHY across the band 1.1-55.2 rps; 1p ONE healthy interval (no hole, no island); 1p IDLE 1.05-4 rps |
| 0.18 | 4 | True | 3 | -0.019 | 1p HEALTHY across the band 1.1-55.2 rps; 1p ONE healthy interval (no hole, no island); 8p AFTER scale-up from 7 (331.2-338.8 rps) |

## Pass 2

Bottoms: {1: 1.0, 2: 29.4, 3: 86.8, 4: 144.2, 5: 203.1, 6: 241.8, 7: 290.2, 8: 313.8}. Training readings per count: {1: 277, 2: 205, 3: 173, 4: 142, 5: 119, 6: 83, 7: 78, 8: 41}.

Chosen γ 0.14: probe failures 0 [], monotone True, held-out (up ↔ down) wakes 3 (35 flagged), margin / noise 0.039, 34 support vectors.

| Pods | Model band (rps) |
|---|---|
| 1 | 1–57 |
| 2 | 34.3–115.7 |
| 3 | 89.3–172.7 |
| 4 | 145.7–228.2 |
| 5 | 204.1–270.4 |
| 6 | 245.6–311.7 |
| 7 | 292.5–332 |
| 8 | 314.8–344 |

| Step | Model deadband | Ramp lag (need) | ≥ |
|---|---|---|---|
| 1|2 | 22.7 | 10.5 | ✓ |
| 2|3 | 26.4 | 12.9 | ✓ |
| 3|4 | 27 | 15.9 | ✓ |
| 4|5 | 24.1 | 15.9 | ✓ |
| 5|6 | 24.8 | 19.9 | ✓ |
| 6|7 | 19.2 | 19.9 | ✗ |
| 7|8 | 17.2 | 18.4 | ✗ |

N and N+2 both healthy: none (allowed: 6&8).

Every γ of the grid:

| γ | Probe failures | Monotone | Held-out wakes | Margin / noise | First failures |
|---|---|---|---|---|---|
| 0.14 | 0 | True | 3 | 0.039 |  |
| 0.13 | 0 | True | 3 | 0.037 |  |
| 0.18 | 0 | True | 4 | 0.0 |  |
| 0.15 | 0 | True | 6 | 0.011 |  |
| 0.2 | 2 | True | 3 | -0.033 | 1p HEALTHY across the band 1.1-55.2 rps; 1p ONE healthy interval (no hole, no island) |
| 0.12 | 2 | True | 5 | -0.004 | 8p AFTER scale-up from 7 (334.6-338.8 rps); 8p HEALTHY across the band 322.4-338.8 rps |
| 0.16 | 2 | True | 5 | -0.022 | 1p HEALTHY across the band 1.1-55.2 rps; 1p ONE healthy interval (no hole, no island) |
| 0.11 | 2 | True | 7 | -0.007 | 8p AFTER scale-up from 7 (333.7-338.8 rps); 8p HEALTHY across the band 322.4-338.8 rps |
| 0.5 | 2 | True | 10 | -0.015 | 1p HEALTHY across the band 1.1-55.2 rps; 1p ONE healthy interval (no hole, no island) |
| 1.0 | 3 | True | 12 | -0.018 | 1p HEALTHY across the band 1.1-55.2 rps; 1p ONE healthy interval (no hole, no island); 1p IDLE 1.05-4 rps |
| 0.1 | 4 | True | 6 | -0.581 | 1p NFR p95 0.35s at every load; 1p NFR 1% errors at every load; 8p AFTER scale-up from 7 (330.4-338.8 rps) |

## Held-out across collections (train on the other two, wakes = 3 flagged readings in a row)

| Collection | Wakes | Flagged / readings |
|---|---|---|
| 1 | 0 | 3/369 |
| 2 | 2 | 17/379 |
| 3 | 0 | 6/370 |

## Each collection alone

| Collection | γ | Probe failures | Bands (rps) |
|---|---|---|---|
| 1 | 0.5 | 1 ['1p IDLE 1.05-4 rps'] | 1.5–56.8 / 34.7–115.4 / 90.9–173.1 / 146.1–224.7 / 203.1–268.4 / 247.5–307.7 / 291–332 / 310.1–344.9 |
| 2 | 0.14 | 0  | 1–57.9 / 34.4–115.1 / 89.3–170.5 / 145–228.2 / 203.1–269 / 241.9–312.4 / 288.8–333.7 / 313.2–347.5 |
| 3 | 0.16 | 1 ['8p AFTER scale-up from 7 (331.2-333.7 rps)'] | 1–58.1 / 33.6–115.1 / 89.1–173.1 / 146.1–227.6 / 204.1–266.3 / 244.3–314.8 / 293.3–331.2 / 310.9–332.9 |

Model criteria (probes + monotone): PASS; saved: True.

