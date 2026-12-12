# A44, second rule: a p that does not fall as ladders are added

Made by `latency_curve_p_rule.py` --reps 1,2,3. Ladders (repetition, pods): 1/1, 1/2, 1/3, 1/4, 1/5, 2/1, 2/2, 2/3, 2/4, 2/5, 3/1, 3/2, 3/3, 3/4, 3/5; AC steps only. A step breaks when any of its three ingress readings is above the NFR. Risk = 5%; 95% intervals from 2000 bootstrap resamples of whole ladders within each pod count (seed 44).

## 1. Per pod count

| Pods | Ladders | Steps (broken) | C(N), 50% break | S(N), 5% break (95% interval) | p(N) (95% interval) | v16 band top | v16 top vs S(N) |
|---|---|---|---|---|---|---|---|
| 1 | 3 | 67 (30) | 66.4 | 54.1 (48.3–60.9) | 0.815 (0.760–0.895) | 56.9 (85.7% of C) | undecided (inside) |
| 2 | 3 | 64 (29) | 133.2 | 118.9 (115.0–123.3) | 0.892 (0.876–0.919) | 115.7 (86.9% of C) | undecided (inside) |
| 3 | 3 | 77 (33) | 200.6 | 185.9 (181.1–194.1) | 0.927 (0.897–0.981) | 173.1 (86.3% of C) | safe (below the interval) |
| 4 | 3 | 77 (33) | 258.3 | 239.3 (233.2–250.0) | 0.927 (0.897–0.981) | 228.2 (88.4% of C) | safe (below the interval) |
| 5 | 3 | 65 (24) | 297.6 | 271.4 (257.9–299.7) | 0.912 (0.899–0.981) | 269.7 (90.6% of C) | undecided (inside) |

## 2. p and whether it reproduces

- **p = min over N of p(N) = 0.815** (set by 1 pod(s)), 95% interval 0.760–0.884, half-width 0.062.
- Reproducible (half-width <= 0.02): **no**. About 29 ladders of 1 pod(s) would bring it there (now 3).

## 3. The latency level these give (the number that is 0.25 s today)

- p95 (+89) at S(N), median over the ladders of N: 1 pod(s) 0.217 s, 2 pod(s) 0.245 s, 3 pod(s) 0.294 s, 4 pod(s) 0.275 s, 5 pod(s) 0.210 s.
- p95 (+89) at p × C(N), median over every ladder: 0.200 s (0.149–0.287).
- Today's 0.25 s sits at 88.8% of C(N) (median over ladders, 63.8%–95.1%).

## 4. Checks (reported, they do not change p)

- A44's first rule on the same ladders: C'(N) = 66.867 / 128.033 / 206.567 / 264.233 / 304.400 rps, p = 0.860.
- Leave one ladder out, binding pod count:
  - without repetition 1: p(1) = 0.863
  - without repetition 2: p(1) = 0.767
  - without repetition 3: p(1) = 0.798
- Each 1-pod ladder alone (C(1), S(1), p(1); start time): rep 1 61.8 / 44.8 / 0.726 (23:06:24); rep 2 68.0 / 59.0 / 0.868 (01:48:56); rep 3 68.0 / 55.8 / 0.821 (05:03:00)
- Other risk levels, p(N) for N = 1/2/3/4/5: 1.0%: 0.711 / 0.832 / 0.886 / 0.886 / 0.863; 2.5%: 0.770 / 0.866 / 0.909 / 0.909 / 0.891; 10.0%: 0.862 / 0.920 / 0.945 / 0.945 / 0.934
- Other NFRs, same rule, p(N) and p: 0.3 s: 0.819 / 0.829 / 0.934 / 0.931 / 0.889 → 0.819; 0.4 s: 0.847 / 0.920 / 0.937 / 0.927 / 0.917 → 0.847; 0.5 s: 0.905 / 0.932 / 0.973 / 0.948 / 0.899 → 0.899
