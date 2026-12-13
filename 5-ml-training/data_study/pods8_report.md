# A46: the system up to 8 pods, the measurements of 12-13/12

Made by `pods8_report.py` from recorded files. The readings R1 and R2 were written in A46 before the data.

## 1. Capacity table (capacity_discovery.py's rules, 3 runs per count)

| Pods | Safe (mean) | Runs | Per pod | Step from N−1 | Breaks 0.35 s (mean) | Runs |
|---|---|---|---|---|---|---|
| 1 | 58.7 | 63.6 / 60 / 52.5 | 58.7 | – | 68.7 | 71 / 71.2 / 63.8 |
| 2 | 116.2 | 116.1 / 112.5 / 120 | 58.1 | +57.5 | 141.2 | 138.6 / 142.5 / 142.5 |
| 3 | 173.6 | 172.3 / 168.7 / 179.9 | 57.9 | +57.4 | 199.9 | 206.1 / 202.4 / 191.2 |
| 4 | 232.4 | 232.3 / 240 / 225 | 58.1 | +58.8 | 257.4 | 262.3 / 255 / 255 |
| 5 | 271.1 | 269.9 / 281.1 / 262.4 | 54.2 | +38.7 | 302.4 | 288.6 / 299.9 / 318.6 |
| 6 | 330.0 | 337.5 / 337.5 / 315 | 55.0 | +58.9 | 352.5 | 360 / 360 / 337.5 |
| 7 | 314.9 | 314.9 / 314.9 / 314.9 | 45.0 | -15.1 | 358.6 | 341.1 / 367.4 / 367.4 |
| 8 | 350.0 | 330 / 360 / 360 | 43.8 | +35.1 | 390.0 | 360 / 390 / 420 |

## 2. The slow ladders, A44's second rule

| Pods | Ladders | Steps (broken) | C(N), 50% (95% interval) | S(N), 5% (95% interval) | C(N) per pod | S / C |
|---|---|---|---|---|---|---|
| 1 | 8 | 192 (87) | 67.1 (65.2–68.5) | 56.6 (52.7–60.2) | 67.1 | 0.845 |
| 2 | 3 | 64 (29) | 133.2 (131.3–134.1) | 118.9 (115.0–123.3) | 66.6 | 0.892 |
| 3 | 3 | 77 (33) | 200.6 (197.9–201.9) | 185.9 (181.1–194.1) | 66.9 | 0.927 |
| 4 | 3 | 77 (33) | 258.3 (254.8–260.0) | 239.3 (233.2–250.0) | 64.6 | 0.927 |
| 5 | 3 | 65 (24) | 297.6 (281.3–305.4) | 271.4 (257.9–299.7) | 59.5 | 0.912 |
| 6 | 3 | 66 (26) | 344.2 (341.9–349.0) | 334.0 (334.0–342.2) | 57.4 | 0.970 |
| 7 | 3 | 76 (29) | 367.0 (355.0–376.5) | 347.9 (341.3–369.6) | 52.4 | 0.948 |
| 8 | 3 | 74 (29) | 393.9 (378.3–409.5) | 368.4 (360.1–402.1) | 49.2 | 0.935 |

## 3. R2: does the N-th pod add capacity?

Declared: yes when the 95% interval of C(N) lies wholly above the point C(N−1); otherwise «not shown».

| N | C(N−1) | C(N) (95% interval) | Gain | Verdict |
|---|---|---|---|---|
| 2 | 67.1 | 133.2 (131.3–134.1) | +66.2 | adds |
| 3 | 133.2 | 200.6 (197.9–201.9) | +67.4 | adds |
| 4 | 200.6 | 258.3 (254.8–260.0) | +57.7 | adds |
| 5 | 258.3 | 297.6 (281.3–305.4) | +39.3 | adds |
| 6 | 297.6 | 344.2 (341.9–349.0) | +46.7 | **adds** |
| 7 | 344.2 | 367.0 (355.0–376.5) | +22.7 | **adds** |
| 8 | 367.0 | 393.9 (378.3–409.5) | +26.9 | **adds** |

## 4–5. Ramp lag and R1: does count N separate from N−1 by load?

Declared: yes when the step safe(N) − safe(N−1) (section 1) is at least the ramp lag of N.

| N | Step safe(N) − safe(N−1) | Ramp lag of N (95th pct) | Verdict | For reference: S(N) − S(N−1) |
|---|---|---|---|---|
| 2 | +57.5 | 10.5 | separates | +62.2 |
| 3 | +57.4 | 12.9 | separates | +67.0 |
| 4 | +58.8 | 15.9 | separates | +53.5 |
| 5 | +38.7 | 15.0 | separates | +32.1 |
| 6 | +58.9 | 19.9 | separates | +62.6 |
| 7 | -15.1 | 12.2 | **does not separate** | +13.9 |
| 8 | +35.1 | 18.4 | separates | +20.5 |

By R1 the useful maximum is **6 pods**.

## 6. For the overlap decision (not a reading)

v16's overlap d0.5 extended: bottom(N) = safe(N−1) − 0.5 × safe(1) = safe(N−1) − 29.4 rps.

| Pods | Band with d0.5 (rps) | Deadband to N+1 | Window [lag(N+1), step to N+1] |
|---|---|---|---|
| 1 | 1.0–58.7 | 29.4 | [10.5, 57.5] |
| 2 | 29.4–116.2 | 29.4 | [12.9, 57.4] |
| 3 | 86.8–173.6 | 29.3 | [15.9, 58.8] |
| 4 | 144.2–232.4 | 29.3 | [15.0, 38.7] |
| 5 | 203.1–271.1 | 29.3 | [19.9, 58.9] |
| 6 | 241.8–330.0 | 29.4 | [12.2, -15.1] empty |
| 7 | 300.6–314.9 | 29.4 | [18.4, 35.1] |
| 8 | 285.5–350.0 | – | – |

Pairs N, N+2 both healthy with d0.5: 6&8.

## 7. After the data (not declared): the 0.25 s point from the slow ladders

A(N) = the 50% point of «a reading of the step is above 0.25 s» (Firth, every step of the count's ladders), 95% interval from 300 bootstrap resamples of whole ladders. The capacity grid's step is 3.75 × N rps (26.25 at 7 pods).

| Pods | A(N) (95% interval) | Safe in the table | A − table | Step A(N) − A(N−1) | Ramp lag of N | Step ≥ lag |
|---|---|---|---|---|---|---|
| 1 | 59.8 (58.1–61.7) | 58.7 | +1.1 | – | 9.4 | – |
| 2 | 113.9 (108.0–120.0) | 116.2 | -2.3 | +54.1 | 10.5 | yes |
| 3 | 173.9 (169.9–177.9) | 173.6 | +0.3 | +60.0 | 12.9 | yes |
| 4 | 232.5 (229.1–234.3) | 232.4 | +0.1 | +58.6 | 15.9 | yes |
| 5 | 277.2 (263.1–287.3) | 271.1 | +6.1 | +44.7 | 15.0 | yes |
| 6 | 325.5 (313.7–341.9) | 330.0 | -4.5 | +48.2 | 19.9 | yes |
| 7 | 338.3 (333.5–347.8) | 314.9 | +23.4 | +12.8 | 12.2 | yes |
| 8 | 352.3 (339.3–362.7) | 350.0 | +2.3 | +14.0 | 18.4 | **no** |

