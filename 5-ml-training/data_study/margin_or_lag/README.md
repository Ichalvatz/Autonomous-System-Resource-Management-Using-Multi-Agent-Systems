# A 5% margin, 5% noise in the training, or correcting the reading's delay? (A51.19, 23/12, exploratory: no rule declared first)
From the repo root: `VARIANT=asis|jitter|95|90 AIOPS_MAX_PODS=6 AIOPS_CAPACITY_TABLE=$PWD/5-ml-training/capacity_table_8pods.json .venv/bin/python3 5-ml-training/data_study/margin_or_lag/train_variants.py` (first), then
`lead_time.py` (recorded up-steps) and `simulate.py <variant> <seconds of look-ahead>` (baseline6_var, seeds 1-4 and 6, 8 phases each; no latency).
