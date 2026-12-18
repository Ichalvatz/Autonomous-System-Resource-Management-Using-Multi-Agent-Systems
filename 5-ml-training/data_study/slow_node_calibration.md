# The slow node's calibration (A50)

Made by `slow_node_calibration.py --report` on 2026-12-18 20:54. The rule: `design_decisions.md` A50, written before the measurement. 120 rps of the mix; the 1-8 model's count is 3; a cell breaks when any of its three ingress readings (+60 / +75 / +89 s of a 90 s step) is above the NFR, and holds when all three are within the safe level.

## calib1.csv

| phase | weight | pods | p95 +60 / +75 / +89 (s) | errors (%) | CPU per request (ms) | lag p99 max (s) | throttled | k6 p95 (s) | power | verdict |
|---|---|---|---|---|---|---|---|---|---|---|
| pass1 | 0 | 3 | 0.118 / 0.118 / 0.113 | 0.000 / 0.000 / 0.000 | 6.8 | 0.108 | 0.18 | 0.117 | AC | holds |
| pass1 | 0 | 4 | 0.093 / 0.098 / 0.093 | 0.000 / 0.000 / 0.000 | 9.3 | 0.092 | 0.11 | 0.090 | AC | holds |
| pass1 | 0 | 5 | 0.075 / 0.074 / 0.074 | 0.000 / 0.000 / 0.000 | 9.2 | 0.083 | 0.08 | 0.076 | AC | holds |
| pass1 | 25 | 3 | 0.485 / 0.522 / 0.471 | 0.000 / 0.000 / 0.000 | 12.9 | 0.451 | 0.37 | 0.522 | AC | breaks |
| pass1 | 25 | 4 | 0.728 / 0.658 / 0.647 | 0.000 / 0.000 / 0.000 | 15.0 | 0.394 | 0.38 | 0.628 | AC | breaks |
| pass1 | 25 | 5 | 0.296 / 0.324 / 0.325 | 0.000 / 0.000 / 0.000 | 16.4 | 0.218 | 0.24 | 0.325 | AC | between |
| pass1 | 50 | 3 | 1.817 / 1.781 / 1.488 | 0.000 / 0.000 / 0.000 | 13.0 | 1.063 | 0.54 | 1.610 | AC | breaks |
| pass1 | 50 | 4 | 0.624 / 0.697 / 0.723 | 0.000 / 0.000 / 0.000 | 15.3 | 0.386 | 0.31 | 0.661 | AC | breaks |
| pass1 | 50 | 5 | 0.461 / 0.392 / 0.498 | 0.000 / 0.000 / 0.000 | 17.0 | 0.733 | 0.16 | 0.671 | BATTERY | breaks |
| pass1 | 100 | 3 | 10.000 / 10.000 / 10.000 | 12.663 / 27.345 / 34.385 | 29.5 | 0.039 | 0.24 | 26.658 | AC | breaks |
| pass1 | 100 | 4 | 0.647 / 0.574 / 0.546 | 0.000 / 0.000 / 0.000 | 14.6 | 0.348 | 0.14 | 0.566 | AC | breaks |
| pass1 | 100 | 5 | 0.632 / 0.642 / 0.658 | 0.000 / 0.000 / 0.000 | 14.9 | 0.532 | 0.08 | 0.646 | AC | breaks |
| pass1 | 200 | 3 | 10.000 / 10.000 / 10.000 | 2.927 / 42.312 / 59.783 | 32.2 | 0.020 | 0.07 | 14.313 | AC | breaks |
| pass1 | 200 | 4 | 10.000 / 10.000 / 10.000 | 0.000 / 0.309 / 29.237 | 21.2 | 0.038 | 0.03 | 17.242 | AC | breaks |
| pass1 | 200 | 5 | 3.621 / 3.865 / 4.046 | 0.000 / 0.000 / 0.000 | 15.8 | 3.085 | 0.01 | 4.010 | AC | breaks |
| control | 0 | 3 | 0.121 / 0.119 / 0.119 | 0.000 / 0.000 / 0.000 | 8.5 | 0.100 | 0.17 | 0.120 | AC | holds |

- Without the neighbour, 3 pods hold (first and control cell): yes.
- Weights that met the rule in the first pass (weight, N*): none.
- Confirmed: none.

