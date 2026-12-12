#!/usr/bin/env python3
"""
How robust is A44's p (12/12, after the data; standard library only, reads latency_curve/run{1,2,3}.csv):
  - per repetition and pod count, the first step with any ingress reading above the NFR, as a share of C'(N)
    (C'(N) = the mean over the repetitions of the first step whose +89 reading breaks the NFR), and that
    repetition's own capacity / C'(N);
  - p without each repetition; p with "the +89 reading" or "2 of 3 readings" as the break; p per pod count alone.

  /usr/bin/python3 -I 5-ml-training/data_study/latency_curve_p_check.py   -> data_study/latency_curve_p_check.md
"""
import csv
import statistics as st
from pathlib import Path

HERE = Path(__file__).resolve().parent
NFR, READ = 0.35, (60, 75, 89)


def load():
    rows = []
    for path in sorted((HERE / "latency_curve").glob("run[0-9].csv")):
        for r in csv.DictReader(open(path)):
            if r["power"] != "AC":
                continue
            d = {"rep": int(r["rep"]), "pods": int(r["pods"]), "rate": float(r["rate"])}
            for t in READ:
                d[t] = float(r[f"p95_{t}"])
                d[f"e{t}"] = float(r[f"err_{t}"] or 0)
            rows.append(d)
    return rows


def main():
    rows = load()
    reps, pods = sorted({r["rep"] for r in rows}), sorted({r["pods"] for r in rows})
    S = {(rep, n): sorted((r for r in rows if r["rep"] == rep and r["pods"] == n), key=lambda r: r["rate"])
         for rep in reps for n in pods}
    S = {k: v for k, v in S.items() if v}          # repetitions 4-7 (12/12) have 1 pod only
    broke = lambda s, t: s[t] > NFR or s[f"e{t}"] > 0.01
    any_b = lambda s: any(broke(s, t) for t in READ)
    end_b = lambda s: broke(s, 89)
    two_b = lambda s: sum(broke(s, t) for t in READ) >= 2

    def cap(rs):
        return {n: st.mean(next(s["rate"] for s in S[(r, n)] if end_b(s)) for r in rs if (r, n) in S) for n in pods}

    def p(rs, bad=any_b, ns=pods):
        c, best = cap(rs), None
        for i in range(161):
            q = 0.50 + 0.005 * i
            if any(bad(s) for r in rs for n in ns for s in S.get((r, n), []) if s["rate"] <= q * c[n]):
                break
            best = round(q, 3)
        return best

    C = cap(reps)
    out = ["# How robust is p (A44, after the data)", "",
           f"C'(N) = {' / '.join(f'{C[n]:.1f}' for n in pods)} rps. Made by `latency_curve_p_check.py`.", "",
           "## The first step with any ingress reading above the NFR, as a share of C'(N)", "",
           "| Pods | " + " | ".join(f"Rep {r}: breaks at (last clean) · own capacity / C'" for r in reps) + " |",
           "|---|" + "---|" * len(reps)]
    for n in pods:
        cells = []
        for r in reps:
            if (r, n) not in S:
                cells.append("–")
                continue
            s = next(s for s in S[(r, n)] if any_b(s))
            own = next(x["rate"] for x in S[(r, n)] if end_b(x))
            last = max(x["rate"] for x in S[(r, n)] if x["rate"] < s["rate"])
            cells.append(f"{s['rate'] / C[n]:.1%} ({last / C[n]:.1%}) · {own / C[n]:.2f}")
        out.append(f"| {n} | " + " | ".join(cells) + " |")
    out += ["", "## p under variations", "",
            f"- All repetitions, any reading (the rule): **{p(reps)}**"]
    for drop in reps:
        out.append(f"- Without repetition {drop}: {p([r for r in reps if r != drop])}")
    out += [f"- The +89 reading only: {p(reps, end_b)}; 2 of the 3 readings: {p(reps, two_b)}",
            "- Each pod count alone: " + ", ".join(f"{n} pod(s) {p(reps, any_b, [n])}" for n in pods), ""]
    (HERE / "latency_curve_p_check.md").write_text("\n".join(out))
    print("\n".join(out))


if __name__ == "__main__":
    main()
