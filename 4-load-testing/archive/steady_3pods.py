"""
Steady check without detector, agent or autoscaler (22/12, design_decisions.md A51.10): do 3 fresh pods still hold
160 rps as in the training data (p95 0.19-0.21 s, median per collection)? Phase A with the user's PDF open in the
browser, phase B with it closed; the same pods and the same load all the way.
  .venv/bin/python3 4-load-testing/archive/steady_3pods.py            run (~15 min), then the report
  .venv/bin/python3 4-load-testing/archive/steady_3pods.py --report   the report only
Rule, before the run: a phase is fine if its median p95 <= 0.25 s and at most 10% of its readings are above 0.35 s.
Phase A = 0:45-5:00 of the 160 rps, phase B = the last 5 minutes. Host CPU per program every 15 s.
"""
import json, statistics as st, subprocess, sys, threading, time
from datetime import datetime
from pathlib import Path
import requests
LT = Path(__file__).resolve().parents[1]; ROOT = LT.parent; ML = ROOT / "5-ml-training"
sys.path[:0] = [str(ML), str(ROOT / "3-ai-agent")]
OUT = LT / "archive" / "steady_3pods.json"; HOST = LT / "archive" / "steady_3pods.host.log"
PODS, RPS, WARM, A, CLOSE, TOTAL, B = 3, 160, ((60, 30), (120, 60)), (45, 300), 300, 720, 300


def host_log(stop):
    with open(HOST, "w") as f:
        while not stop.is_set():
            rows = [l.split(None, 1) for l in subprocess.run(["ps", "-Ao", "pcpu,comm", "-r"], capture_output=True, text=True).stdout.splitlines()[1:]]
            web = sum(float(c) for c, n in rows if "WebKit" in n or "Safari" in n)
            vm = sum(float(c) for c, n in rows if "Virtualization" in n)
            k6 = sum(float(c) for c, n in rows if n.strip().endswith("k6"))
            f.write(json.dumps(dict(t=time.time(), all=round(sum(float(c) for c, _ in rows)), vm=round(vm), k6=round(k6), browser=round(web))) + "\n")
            f.flush(); stop.wait(15)


def run():
    import k6_driver
    k6_driver.scale(PODS); k6_driver.restart_and_wait(PODS); k6_driver.make_token_pool()
    k6 = lambda rate, sec: subprocess.run(["k6", "run", "-e", f"RATE={rate}", "-e", f"DURATION={sec}s", "-e", f"TOKENS_FILE={ML / 'k6_tokens.json'}",
                                           str(LT / "k6" / "constant_rate.js")], capture_output=True, text=True)
    stop = threading.Event(); threading.Thread(target=host_log, args=(stop,), daemon=True).start()
    for rate, sec in WARM: k6(rate, sec)
    t0 = time.time(); OUT.write_text(json.dumps({"t0": t0}))
    print("160 rps from", datetime.fromtimestamp(t0).strftime("%H:%M:%S"), "| close the PDF at", datetime.fromtimestamp(t0 + CLOSE).strftime("%H:%M:%S"), flush=True)
    r = k6(RPS, TOTAL); stop.set(); time.sleep(12)
    OUT.write_text(json.dumps({"t0": t0, "t1": time.time(), "k6_tail": r.stdout[-1800:]}))


def report():
    import nfr_metrics as nfr
    d = json.loads(OUT.read_text()); t0 = d["t0"]
    s = nfr.fetch_range(t0, t0 + TOTAL)
    s = {k: {float(t): float(v) for t, v in x.items()} for k, x in s.items()}
    host = [json.loads(l) for l in HOST.read_text().splitlines()]
    B_ = 'pod=~"aiops-backend-deployment.*"'
    def q(e, t):
        r = requests.get("http://prometheus.aiops/api/v1/query", params=dict(query=e, time=t), timeout=20).json()["data"]["result"]
        return float(r[0]["value"][1]) if r else float("nan")
    for name, lo, hi in (("A, PDF open", *A), ("B, PDF closed", TOTAL - B, TOTAL)):
        T = [t for t in s["latency_p95"] if t0 + lo <= t <= t0 + hi]
        p = [s["latency_p95"][t] for t in T]; h = [x for x in host if t0 + lo <= x["t"] <= t0 + hi]
        ms = [1000 * s["avg_cpu_per_pod"][t] * s["ready_replicas"][t] / s["throughput"][t] for t in T if t in s["avg_cpu_per_pod"]]
        W = f"[{hi - lo}s]"
        login = 1000 * q(f'sum(rate(http_request_duration_seconds_sum{{{B_},route=~".*login.*"}}{W}))/sum(rate(http_request_duration_seconds_count{{{B_},route=~".*login.*"}}{W}))', t0 + hi)
        over = sum(x > .35 for x in p) / len(p); ok = st.median(p) <= .25 and over <= .10
        print(f"{name}: {'FINE' if ok else 'BAD'} | p95 median {st.median(p):.2f} max {max(p):.2f} s, over 0.35 s {100 * over:.0f}% of {len(p)} | "
              f"{st.median(s['throughput'][t] for t in T):.0f} rps, ready {min(s['ready_replicas'][t] for t in T):.0f}-{max(s['ready_replicas'][t] for t in T):.0f} | "
              f"{st.median(ms):.1f} ms CPU/request, login {login:.0f} ms | Mac: all {st.mean(x['all'] for x in h):.0f}%, VM {st.mean(x['vm'] for x in h):.0f}%, "
              f"browser {st.mean(x['browser'] for x in h):.0f}%, k6 {st.mean(x['k6'] for x in h):.0f}% of a core")
    print("p95 per minute:", " ".join(f"{int(m)}:{st.median(v):.2f}" for m in range(TOTAL // 60) if (v := [x for t, x in s["latency_p95"].items() if m * 60 <= t - t0 < (m + 1) * 60])))
    print("browser % per minute:", " ".join(f"{m}:{st.mean(v):.0f}" for m in range(TOTAL // 60) if (v := [x["browser"] for x in host if m * 60 <= x["t"] - t0 < (m + 1) * 60])))


if __name__ == "__main__":
    if "--report" not in sys.argv: run()
    report()
