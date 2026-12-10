"""
The two gamma figures of the presentation for v16's model (2026-12-06; the v14 ones are in make_presentation_figures.py):

  gamma_hills_v16.png   what gamma is: the support vectors of 1 pod as hills along the load and their sum against the
                        threshold, for v16's gamma 0.14 and for gamma 1.0 of the same grid
  gamma_choice_v16.png  how gamma was chosen, both sides on 1 pod: the healthy intervals of every gamma of the grid, and
                        the p95 each one tolerates at each load before it calls an anomaly
  gamma_grid_v16.json   the selection of the grid (train_health_baseline.search) on v16's training readings: per gamma
                        the failed range probes, monotonicity, held-out wake-ups, margin; in the order of the rule

v16's model is data_study/candidates/p025_d0.5 (A37): the 3 collections of 27/11 cut at the safe level 0.25 s with
even overlaps (d 0.5), 916 readings, gamma 0.14 by the rule of A28/A31 on the grid of A35. The script first checks that
the refit with gamma 0.14 gives the deployed model's decisions.

Run from the repo root:  .venv/bin/python3 thesis_notes/figures/make_v16_gamma_figures.py
"""
import json
import os
import sys

import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path[:0] = [os.path.join(ROOT, "3-ai-agent"), os.path.join(ROOT, "5-ml-training"),
                os.path.join(ROOT, "5-ml-training", "data_study")]
import health_model as hm  # noqa: E402
import train_health_baseline as thb  # noqa: E402
import study as ds  # noqa: E402

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "presentation")
INK, MUTED, BG, GRID = "#14213D", "#5B6577", "#FBFAF7", "#E4E1DA"
AGENT, HPA, NFR_C, FILL = "#D9731A", "#3A6EA5", "#A23B4C", "#F4DFC6"
plt.rcParams.update({
    "font.size": 18, "axes.titlesize": 19, "axes.labelsize": 18, "legend.fontsize": 16,
    "xtick.labelsize": 16, "ytick.labelsize": 16, "axes.edgecolor": MUTED, "axes.labelcolor": INK,
    "text.color": INK, "xtick.color": MUTED, "ytick.color": MUTED, "axes.facecolor": BG, "figure.facecolor": BG,
    "savefig.facecolor": BG, "axes.grid": True, "grid.color": GRID, "grid.linewidth": 1, "axes.spines.top": False,
    "axes.spines.right": False, "legend.frameon": False, "axes.titleweight": "bold", "axes.titlelocation": "left",
})

bundle = hm.load(os.path.join(ROOT, "5-ml-training", "data_study", "candidates", "p025_d0.5", "health_model.pkl"))
ds.with_level(0.25)
health, _, _ = ds.cut(ds.collections(), 0.25, "d0.5")
params = bundle["params"]
CHOSEN = bundle["gamma"]


def gamma_bundle(gamma):
    if gamma == CHOSEN:
        return bundle
    return {"model": thb.fit(params, health, gamma), "params": params, "gamma": gamma}


def check():
    """The refit with the chosen gamma must reproduce the deployed decisions (same data, same method)."""
    assert len(health) == 916, len(health)
    refit = {"model": thb.fit(params, health, CHOSEN), "params": params, "gamma": CHOSEN}
    diff = max(float(np.max(np.abs(hm.decision(refit, health.to_dict("records")) - hm.decision(bundle, health.to_dict("records"))))),
               *(float(np.max(np.abs(hm.decision(refit, thb.rows_at(thb.SCAN, n)) - hm.decision(bundle, thb.rows_at(thb.SCAN, n)))))
                 for n in range(1, 6)))
    print(f"refit gamma {CHOSEN} vs the deployed model: max |decision difference| = {diff:.2e}")
    assert diff < 1e-6


def save(fig, name):
    os.makedirs(OUT, exist_ok=True)
    fig.savefig(os.path.join(OUT, name), dpi=160, bbox_inches="tight")
    plt.close(fig)
    print("wrote", name)


def grid():
    results = thb.search(health)
    rows = [{k: r[k] for k in ("gamma", "probe_failures", "failed", "monotone", "held_out_wakes", "held_out_flagged",
                               "held_out_total", "margin_over_noise", "support_vectors")}
            | {"intervals_1pod": [[round(a, 2), round(b, 2)] for a, b in r["intervals"][1]]} for r in results]
    with open(os.path.join(OUT, "gamma_grid_v16.json"), "w") as f:
        json.dump(rows, f, indent=1)
    for r in rows:
        print(f"gamma {r['gamma']:<5} probes failed {r['probe_failures']:<2} monotone {r['monotone']!s:<5} held-out wakes "
              f"{r['held_out_wakes']} flagged {r['held_out_flagged']}/{r['held_out_total']} margin {r['margin_over_noise']} "
              f"sv {r['support_vectors']} 1 pod {r['intervals_1pod']} {r['failed'][:4]}")
    return rows


def fig_hills():
    loads = np.geomspace(0.6, 300, 3000)
    x = np.log(loads)
    h1 = health[health["replicas"] == 1]["throughput"]
    fig, axes = plt.subplots(1, 2, figsize=(16.6, 6.2), sharey=True)
    for ax, gamma in zip(axes, (CHOSEN, 1.0)):
        m = gamma_bundle(gamma)["model"]
        rho, sv, a = float(m.offset_[0]), m.support_vectors_, m.dual_coef_[0]
        one = np.round(sv[:, 3] / hm.POD_SEPARATION) == 1
        hills = a[one][None] * np.exp(-gamma * (x[:, None] - sv[one, 0][None]) ** 2) / rho
        total = hills.sum(1)
        for i in range(hills.shape[1]):
            ax.plot(loads, hills[:, i], color=HPA, lw=1.6, alpha=0.75, label="ένας λόφος ανά support vector" if i == 0 else None)
        ax.plot(loads, total, color=INK, lw=3.2, label="το άθροισμα")
        ax.axhline(1.0, color=NFR_C, ls="--", lw=2)
        ax.fill_between(loads, 0, 1.25, where=total >= 1.0, color=FILL, alpha=0.7, lw=0, label="υγιές (άθροισμα ≥ κατώφλι)")
        edges = np.flatnonzero(np.diff((total >= 1.0).astype(int)))
        for lo_i, hi_i in zip(edges[1::2], edges[2::2]):
            mid = np.sqrt(loads[lo_i] * loads[hi_i])
            ax.annotate("τρύπα", (mid, 1.0), (mid, 1.17), ha="center", fontsize=14, color=NFR_C,
                        arrowprops={"arrowstyle": "->", "color": NFR_C, "lw": 1.6})
        units = 1 / np.sqrt(gamma)
        ax.plot([h1.min(), h1.max()], [0.03, 0.03], color=MUTED, lw=3)
        ax.set_xscale("log")
        ax.set_xlim(0.6, 300)
        ax.set_ylim(0, 1.25)
        ax.set_xticks([1, 3, 10, 30, 100, 300])
        ax.set_xticklabels(["1", "3", "10", "30", "100", "300"])
        ax.set_xlabel("φορτίο (αιτήματα/s), 1 pod")
        ax.set_title(f"γ {gamma}: {int(one.sum())} λόφοι, 37% σε {units:.2g} μονάδ{'α' if units == 1 else 'ες'} (×{np.exp(units):.2g} φορτίο)",
                     fontsize=17)
    axes[0].set_ylabel("ύψος / κατώφλι ρ")
    axes[0].text(290, 1.02, "κατώφλι ρ", color=NFR_C, fontsize=14, va="bottom", ha="right")
    axes[0].text(np.sqrt(h1.min() * h1.max()), 0.06, "δεδομένα του 1 pod", ha="center", fontsize=14, color=MUTED)
    fig.tight_layout()
    fig.legend(*axes[0].get_legend_handles_labels(), loc="lower center", bbox_to_anchor=(0.5, 1.0), ncol=3, fontsize=15)
    save(fig, "gamma_hills_v16.png")


def fig_choice(rows):
    ok_gammas = {r["gamma"] for r in rows if r["probe_failures"] == 0 and r["monotone"]}
    gammas = sorted(r["gamma"] for r in rows)
    cmap = plt.get_cmap("Blues")
    color = {g: (AGENT if g == CHOSEN else cmap(0.35 + 0.6 * i / max(1, len(gammas) - 1))) for i, g in enumerate(gammas)}
    loads = thb.SCAN[(thb.SCAN >= 0.8) & (thb.SCAN <= 80)]
    h1 = health[health["replicas"] == 1]["throughput"]
    fig, (left, right) = plt.subplots(1, 2, figsize=(16.6, 7.2), gridspec_kw={"width_ratios": [1, 1.15]})
    for y, gamma in enumerate(reversed(gammas)):
        b = gamma_bundle(gamma)
        iv = thb.intervals(b, 1)
        for a, z in iv:
            left.plot([a, z], [y, y], color=color[gamma], lw=10, solid_capstyle="butt")
        holes = len(iv) - 1
        verdict = "✓" if gamma in ok_gammas else "✗"
        left.text(105, y, ("1 διάστημα" if holes == 0 else f"{holes} τρύπ{'α' if holes == 1 else 'ες'}") + f"  {verdict}",
                  va="center", fontsize=14, color=NFR_C if gamma not in ok_gammas else INK)
        if gamma in ok_gammas or gamma in (0.1, 1.0):
            r, p95, _ = thb.tolerance(b, 1, loads)
            ok = hm.decision(b, thb.rows_at(loads, 1)) >= 0
            right.plot(loads, np.where(ok, p95, np.nan), color=color[gamma], lw=3.6 if gamma == CHOSEN else 2.0,
                       zorder=5 if gamma == CHOSEN else 3, ls="-" if gamma in ok_gammas else ":", label=f"γ {gamma}")
            if gamma == CHOSEN:
                k = int(np.nanargmax(np.where(ok, p95, np.nan)))
                right.text(loads[k], p95[k] + 0.004, f"ως {p95[k]:.3f} s", ha="center", va="bottom", fontsize=15,
                           color=AGENT, fontweight="bold")
    left.plot([h1.min(), h1.max()], [-0.8, -0.8], color=MUTED, lw=3)
    left.text(105, -0.8, "δεδομένα", va="center", fontsize=14, color=MUTED)
    left.set_yticks(range(len(gammas)))
    left.set_yticklabels([f"γ {g}" for g in reversed(gammas)], fontsize=14)
    left.set_ylim(-1.4, len(gammas) - 0.4)
    left.grid(axis="y", visible=False)
    left.set_title("Υγιή διαστήματα του 1 pod (✓ περνά όλους τους ελέγχους)", fontsize=17)
    left.set_xlabel("φορτίο που το μοντέλο λέει υγιές (αιτήματα/s)")
    right.set_title("p95 που ανέχεται πριν πει ανωμαλία, 1 pod", fontsize=17)
    right.set_ylabel("p95 (s)")
    right.set_xlabel("φορτίο (αιτήματα/s), 1 pod")
    right.axhline(0.35, color=NFR_C, ls="--", lw=2)
    right.axhline(0.25, color=MUTED, ls=":", lw=2)
    right.text(0.85, 0.352, "NFR 0.35 s", color=NFR_C, fontsize=14, va="bottom")
    right.text(0.85, 0.252, "ασφαλές επίπεδο 0.25 s", color=MUTED, fontsize=14, va="bottom")
    right.set_ylim(0.24, 0.40)
    handles, labels = right.get_legend_handles_labels()
    right.legend(handles, labels, loc="upper right", fontsize=13, ncol=2, handlelength=1.6)
    for ax in (left, right):
        ax.set_xscale("log")
        ax.set_xlim(0.8, 80 if ax is right else 200)
        ax.set_xticks([1, 3, 10, 30, 60])
        ax.set_xticklabels(["1", "3", "10", "30", "60"])
    fig.tight_layout()
    save(fig, "gamma_choice_v16.png")


if __name__ == "__main__":
    check()
    rows = grid()
    fig_hills()
    fig_choice(rows)
