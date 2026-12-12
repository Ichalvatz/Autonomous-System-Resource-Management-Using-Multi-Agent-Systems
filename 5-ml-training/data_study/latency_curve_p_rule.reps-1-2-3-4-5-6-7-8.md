# A44, second rule: a p that does not fall as ladders are added

Made by `latency_curve_p_rule.py` --reps 1,2,3,4,5,6,7,8. Ladders (repetition, pods): 1/1, 1/2, 1/3, 1/4, 1/5, 2/1, 2/2, 2/3, 2/4, 2/5, 3/1, 3/2, 3/3, 3/4, 3/5, 4/1, 5/1, 6/1, 7/1, 8/1; AC steps only. A step breaks when any of its three ingress readings is above the NFR. Risk = 5%; 95% intervals from 2000 bootstrap resamples of whole ladders within each pod count (seed 44).

## 1. Per pod count

| Pods | Ladders | Steps (broken) | C(N), 50% break | S(N), 5% break (95% interval) | p(N) (95% interval) | v16 band top | v16 top vs S(N) |
|---|---|---|---|---|---|---|---|
| 1 | 8 | 192 (87) | 67.1 | 56.6 (52.5–60.3) | 0.845 (0.797–0.889) | 56.9 (84.9% of C) | undecided (inside) |
| 2 | 3 | 64 (29) | 133.2 | 118.9 (115.0–123.3) | 0.892 (0.876–0.919) | 115.7 (86.9% of C) | undecided (inside) |
| 3 | 3 | 77 (33) | 200.6 | 185.9 (181.1–194.1) | 0.927 (0.897–0.981) | 173.1 (86.3% of C) | safe (below the interval) |
| 4 | 3 | 77 (33) | 258.3 | 239.3 (233.2–250.0) | 0.927 (0.897–0.981) | 228.2 (88.4% of C) | safe (below the interval) |
| 5 | 3 | 65 (24) | 297.6 | 271.4 (257.9–299.7) | 0.912 (0.899–0.981) | 269.7 (90.6% of C) | undecided (inside) |

## 2. p and whether it reproduces

- **p = min over N of p(N) = 0.845** (set by 1 pod(s)), 95% interval 0.797–0.886, half-width 0.045.
- Reproducible (half-width <= 0.02): **no**. About 41 ladders of 1 pod(s) would bring it there (now 8).

## 3. The latency level these give (the number that is 0.25 s today)

- p95 (+89) at S(N), median over the ladders of N: 1 pod(s) 0.235 s, 2 pod(s) 0.245 s, 3 pod(s) 0.294 s, 4 pod(s) 0.275 s, 5 pod(s) 0.210 s.
- p95 (+89) at p × C(N), median over every ladder: 0.216 s (0.183–0.306).
- Today's 0.25 s sits at 87.5% of C(N) (median over ladders, 63.8%–95.1%).

## 4. Checks (reported, they do not change p)

- A44's first rule on the same ladders: C'(N) = 67.150 / 128.033 / 206.567 / 264.233 / 304.400 rps, p = 0.855.
- Leave one ladder out, binding pod count:
  - without repetition 1: p(1) = 0.862
  - without repetition 2: p(1) = 0.836
  - without repetition 3: p(1) = 0.843
  - without repetition 4: p(1) = 0.842
  - without repetition 5: p(1) = 0.840
  - without repetition 6: p(1) = 0.856
  - without repetition 7: p(1) = 0.833
  - without repetition 8: p(1) = 0.841
- 1 pod, repetitions 1–3 (10–11/12), 3 ladders: p(1) = 0.815 (0.760–0.895), C(1) = 66.4, S(1) = 54.1 rps
- 1 pod, repetitions 4– (after the rule), 5 ladders: p(1) = 0.855 (0.810–0.906), C(1) = 67.5, S(1) = 57.7 rps
- Each 1-pod ladder alone (C(1), S(1), p(1); start time): rep 1 61.8 / 44.8 / 0.726 (23:06:24); rep 2 68.0 / 59.0 / 0.868 (01:48:56); rep 3 68.0 / 55.8 / 0.821 (05:03:00); rep 4 69.4 / 58.3 / 0.840 (12:21:58); rep 5 66.6 / 55.6 / 0.835 (13:00:47); rep 6 68.0 / 50.5 / 0.743 (13:41:11); rep 7 69.4 / 64.7 / 0.933 (14:21:31); rep 8 63.9 / 54.8 / 0.858 (15:32:39)
- Other risk levels, p(N) for N = 1/2/3/4/5: 1.0%: 0.757 / 0.832 / 0.886 / 0.886 / 0.863; 2.5%: 0.807 / 0.866 / 0.909 / 0.909 / 0.891; 10.0%: 0.884 / 0.920 / 0.945 / 0.945 / 0.934
- Other NFRs, same rule, p(N) and p: 0.3 s: 0.834 / 0.829 / 0.934 / 0.931 / 0.889 → 0.829; 0.4 s: 0.879 / 0.920 / 0.937 / 0.927 / 0.917 → 0.879; 0.5 s: 0.881 / 0.932 / 0.973 / 0.948 / 0.899 → 0.881
