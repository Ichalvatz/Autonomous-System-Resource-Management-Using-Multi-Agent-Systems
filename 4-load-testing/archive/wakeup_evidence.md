# The evidence in every recorded wake-up (A51.3)

Made by `archive/wakeup_evidence.py`. The NFR is broken when the ingress p95 is over 0.35 s or the errors over 1%.

| Case | Kind | Pods | p95 (s) | Errors | NFR broken | CPU per request, x reference | Pod p95 (s) | Loop lag (s) | Throttled | 5xx/s | Live |
|---|---|---|---|---|---|---|---|---|---|---|---|
| slownode-17_14:46 | needs pods | 3 | 0.37 | 0.0% | yes | 1.42 | 0.22 | 0.27 | 40% | 0.0 | hold 4 (model 3) |
| slownode-17_14:48 | needs pods | 4 | 0.48 | 0.0% | yes | 1.59 | 0.20 | 0.32 | 32% | 0.0 | hold 6 (model 3) |
| stuck-18_21:05 | fault | 1 | 4.54 | 65.7% | yes | 0.45 | 4.45 | 0.01 | 5% | 2.9 | restart |
| cpuhog-18_22:05 | fault | 1 | 1.26 | 0.0% | yes | 1.55 | 0.11 | 1.10 | 56% | 0.0 | restart |
| mixshift20-18_22:51 | needs pods | 1 | 0.79 | 0.0% | yes | 1.37 | 0.26 | 0.19 | 73% | 0.0 | restart |
| mixshift20-18_22:52 | needs pods | 1 | 0.65 | 0.0% | yes | 1.46 | 0.19 | 0.38 | 75% | 0.0 | scale 1->2 |
| mixshift20-18_22:58 | needs pods | 2 | 0.38 | 0.0% | yes | 1.36 | 0.16 | 0.21 | 45% | 0.0 | no action |
| mixshift20-18_23:00 | needs pods | 2 | 1.44 | 0.0% | yes | 1.70 | 0.42 | 1.45 | 80% | 0.0 | scale 2->4 |
| mixshift20-18_23:01 | needs pods | 2 | 0.99 | 0.0% | yes | 1.58 | 0.36 | 0.96 | 64% | 0.0 | hold 4 (model 2) |
| baseline8_var_s6-19_00:09 | normal | 7 | 0.28 | 0.0% | no | 1.22 | 0.12 | 0.40 | 42% | 0.0 | no action |
| baseline8_var_s6-19_00:11 | normal | 7 | 0.27 | 0.0% | no | 1.18 | 0.12 | 0.24 | 41% | 0.0 | no action |
| baseline8_var_s6-19_00:14 | normal | 8 | 0.31 | 0.0% | no | 1.48 | 0.23 | 0.25 | 51% | 0.0 | no action |
| baseline8_var_s6-19_00:15 | normal | 8 | 0.34 | 0.0% | no | 1.31 | 0.23 | 0.22 | 43% | 0.0 | no action |
| baseline8_var_s6-19_00:16 | normal | 8 | 0.30 | 0.0% | no | 1.33 | 0.21 | 0.30 | 46% | 0.0 | no action |
| stuck-06_15:32 | fault | 1 | 4.59 | 65.5% | yes | 1.02 | 3.86 | 0.01 | 7% | 1.5 | restart |
| cpuhog-06_16:16 | fault | 1 | 1.20 | 0.0% | yes | 1.31 | 0.10 | 1.43 | 57% | 0.0 | restart |
| stuck-06_20:03 | fault | 1 | 4.61 | 61.1% | yes | 0.84 | 4.00 | 0.01 | 9% | 2.2 | restart |
| cpuhog-06_20:47 | fault | 1 | 1.40 | 0.0% | yes | 1.85 | 0.30 | 1.21 | 90% | 0.0 | restart |
| stuck-07_00:34 | fault | 1 | 4.62 | 62.2% | yes | 0.55 | 4.49 | 0.02 | 6% | 4.1 | restart |
| cpuhog-07_01:18 | fault | 1 | 1.09 | 0.0% | yes | 1.77 | 0.11 | 1.17 | 63% | 0.0 | restart |
| stuck-07_05:05 | fault | 1 | 4.63 | 55.4% | yes | 0.83 | 4.50 | 0.02 | 9% | 4.4 | restart |
| cpuhog-07_05:49 | fault | 1 | 0.96 | 0.0% | yes | 1.72 | 0.10 | 0.81 | 50% | 0.0 | restart |
| baseline8-13_14:32 | normal | 6 | 0.31 | 0.0% | no | 1.19 | 0.14 | 0.22 | 46% | 0.0 | no action |
| baseline8-13_14:35 | normal | 6 | 0.28 | 0.0% | no | 1.20 | 0.12 | 0.26 | 45% | 0.0 | restart |
| baseline8-13_14:40 | normal | 8 | 0.66 | 0.0% | yes | 1.43 | 0.37 | 0.49 | 70% | 0.0 | no action |
| baseline8-13_14:43 | normal | 8 | 0.36 | 0.0% | yes | 1.30 | 0.23 | 0.27 | 48% | 0.0 | no action |
| baseline8-13_14:47 | normal | 8 | 0.31 | 0.0% | no | 1.39 | 0.17 | 0.31 | 48% | 0.0 | no action |
| baseline8-13_14:50 | normal | 6 | 0.34 | 0.0% | no | 1.28 | 0.20 | 0.28 | 52% | 0.0 | no action |
| baseline8-13_16:28 | normal | 6 | 0.28 | 0.0% | no | 1.13 | 0.11 | 0.22 | 42% | 0.0 | no action |
| baseline8-13_16:34 | normal | 7 | 0.31 | 0.0% | no | 1.25 | 0.14 | 0.14 | 48% | 0.0 | restart |
| baseline8-13_16:39 | normal | 8 | 0.59 | 0.0% | yes | 1.08 | 0.25 | 0.48 | 62% | 0.0 | no action |
| baseline8_var_s6-19_03:45 | normal | 6 | 0.28 | 0.0% | no | 1.21 | 0.11 | 0.21 | 49% | 0.0 | restart |

needs pods: the NFR was broken in 7 of 7; fault: the NFR was broken in 10 of 10; normal: the NFR was broken in 3 of 15.
