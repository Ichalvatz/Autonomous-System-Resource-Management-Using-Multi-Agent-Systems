# How robust is p (A44, after the data)

C'(N) = 66.9 / 128.0 / 206.6 / 264.2 / 304.4 rps. Made by `latency_curve_p_check.py`.

## The first step with any ingress reading above the NFR, as a share of C'(N)

| Pods | Rep 1: breaks at (last clean) · own capacity / C' | Rep 2: breaks at (last clean) · own capacity / C' | Rep 3: breaks at (last clean) · own capacity / C' |
|---|---|---|---|
| 1 | 86.3% (84.2%) · 0.86 | 98.7% (96.6%) · 1.09 | 92.4% (90.5%) · 1.05 |
| 2 | 101.5% (99.3%) · 1.01 | 101.5% (99.3%) · 1.01 | 97.1% (94.8%) · 0.97 |
| 3 | 91.0% (89.0%) · 1.03 | 96.8% (94.8%) · 1.01 | 96.8% (94.8%) · 0.97 |
| 4 | 97.4% (95.5%) · 1.03 | 93.5% (91.6%) · 0.99 | 97.4% (95.5%) · 0.97 |
| 5 | 89.4% (87.4%) · 0.97 | 101.3% (99.3%) · 1.01 | 101.3% (99.3%) · 1.01 |

## p under variations

- All repetitions, any reading (the rule): **0.86**
- Without repetition 1: 0.86
- Without repetition 2: 0.9
- Without repetition 3: 0.88
- The +89 reading only: 0.86; 2 of the 3 readings: 0.9
- Each pod count alone: 1 pod(s) 0.86, 2 pod(s) 0.97, 3 pod(s) 0.905, 4 pod(s) 0.935, 5 pod(s) 0.89
