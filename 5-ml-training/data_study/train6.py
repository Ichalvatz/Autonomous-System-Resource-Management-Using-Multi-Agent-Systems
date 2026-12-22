"""A51.17 (2026-12-22, trial): train8.py's method on the readings of 1-6 pods only. No new measurement.
  AIOPS_MAX_PODS=6 AIOPS_CAPACITY_TABLE=$PWD/5-ml-training/capacity_table_8pods.json .venv/bin/python3 5-ml-training/data_study/train6.py
  -> data_study/train6.md / train6.json, data_study/candidates/p025_6pods/health_model.pkl"""
import sys
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import train8  # noqa: E402
train8.PODS = list(range(1, 7))
train8.OUT_DIR = HERE / "candidates" / "p025_6pods"
train8.REPORT, train8.JSON = HERE / "train6.md", HERE / "train6.json"
if __name__ == "__main__":
    train8.main()
    train8.REPORT.write_text(train8.REPORT.read_text().replace("# A47: the health model for 1–8 pods (declared before training)", "# A51.17: the health model for 1–6 pods (trial)", 1).replace("Made by `train8.py`.", "Made by `train6.py` with train8.py's method.", 1))
