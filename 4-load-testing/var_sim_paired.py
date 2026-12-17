"""Topics 9 + 11 (17/12, after the user asked whether the trend look-ahead spoils the data): L1, the same 200 seeds with
and without the look-ahead, paired. Prints the medians and the paired differences."""
import random, sys, numpy as np
sys.path.insert(0, "/Users/ioannischalvatzis/Documents/LLM_AGENT/4-load-testing")
import var_sim as vs
orig = vs._target
def runs(lookahead):
    vs._target = orig if lookahead else (lambda r, n, t: orig(r, n, None))
    out = []
    for s in vs.SEEDS:
        st, co = vs.baseline8_var.profile(s, 0.10, 0.025, (2, 4))
        out.append(vs.simulate(st, co, random.Random(s)))
    vs._target = orig
    return out
on, off = runs(True), runs(False)
for k in ["replica_min", "correct_pct", "over_s", "under_s", "under_true_s", "requests"]:
    d = np.array([a[k] - b[k] for a, b in zip(on, off)])
    print(f"{k:14s} with {np.median([a[k] for a in on]):7.1f}  without {np.median([b[k] for b in off]):7.1f}  "
          f"paired diff median {np.median(d):+.1f}  mean {d.mean():+.2f}  runs differ {np.sum(d != 0)}")
# where the under_true difference comes from: seconds per run where look-ahead had more ready pods
