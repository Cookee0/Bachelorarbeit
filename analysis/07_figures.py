"""Schritt 7: Abbildungen (PNG, 300 dpi).
Braucht results/tables/20_H1_marginal_probs.csv und 22_H3_marginal_probs.csv aus models.R."""

import matplotlib

matplotlib.use("Agg")
import config as C
import matplotlib.pyplot as plt
import pandas as pd
from common import load_runs, own

INK, INK2, GRID, SURFACE = "#0b0b0b", "#52514e", "#e4e3df", "#ffffff"
SERIES = {
    "1.7b": "#2a78d6",
    "4b": "#eb6834",
    "8b": "#1baf7a",
}  # feste Reihenfolge, nicht zyklisch
OUTCOME = {
    "correct": "#2a78d6",
    "wrong": "#eb6834",
    "error": "#1baf7a",
    "refusal": "#eda100",
}
OUT_LABEL = {
    "correct": "korrekt",
    "wrong": "falsch",
    "error": "Fehler",
    "refusal": "Verweigerung",
}
MARKERS = {"1.7b": "o", "4b": "s", "8b": "D"}  # zweite Kodierung neben der Farbe

plt.rcParams.update(
    {
        "font.family": "Arial",
        "font.size": 10,
        "axes.edgecolor": INK2,
        "axes.labelcolor": INK2,
        "xtick.color": INK2,
        "ytick.color": INK2,
        "text.color": INK,
        "axes.spines.top": False,
        "axes.spines.right": False,
    }
)
C.FIGURES.mkdir(parents=True, exist_ok=True)

# --- Abbildung 1: Test-Suite-Genauigkeit mit 95-%-KI, eigener vs. gemeinsamer Kontext ---
# Modellbasierte Genauigkeit je Zelle (über die Fragen gemittelt, KI per Delta-Methode) aus models.R
fig, axes = plt.subplots(1, 2, figsize=(16 / 2.54, 7.5 / 2.54), sharey=True)
for ax, src, title in zip(
    axes,
    ["20_H1_marginal_probs.csv", "22_H3_marginal_probs.csv"],
    ["Eigener Kontext", "Gemeinsamer 8B-Kontext"],
):
    f = C.TABLES / src
    if not f.exists():  # im Probelauf kann ein Modell übersprungen worden sein
        ax.text(1, 50, "kein Modell geschätzt", ha="center", fontsize=8, color=INK2)
        b = None
    else:
        b = pd.read_csv(f).rename(columns={"contrast": "level"})
    for i, m in enumerate(C.MODELS):
        if b is None:
            break
        s = b[b.model == m].set_index("level").loc[["A", "B", "C"]]
        x = [
            j + (i - 1) * 0.08 for j in range(3)
        ]  # leicht versetzt, damit KIs nicht überlappen
        ax.errorbar(
            x,
            s.estimate,
            yerr=[s.estimate - s["asymp.LCL"], s["asymp.UCL"] - s.estimate],
            color=SERIES[m],
            marker=MARKERS[m],
            markersize=6,
            linewidth=2,
            capsize=0,
            elinewidth=1.2,
            label=C.MODEL_LABEL[m],
        )
    ax.axhline(C.THRESH_ACC * 100, color=INK2, linewidth=1, linestyle=(0, (4, 3)))
    ax.set_xticks(range(3), ["A", "B", "C"])
    ax.set_xlabel("Bedingung", fontsize=9)
    ax.set_title(title, fontsize=10, loc="left", color=INK)
    ax.set_ylim(0, 100)
    ax.yaxis.grid(True, color=GRID, linewidth=0.8)
    ax.set_axisbelow(True)
axes[0].set_ylabel("Test-Suite-Genauigkeit (%)")
axes[1].text(
    2.25, C.THRESH_ACC * 100 + 1.5, "Schwelle 80 %", ha="right", fontsize=8, color=INK2
)
if axes[0].get_legend_handles_labels()[0]:
    axes[0].legend(
        frameon=False, fontsize=8, loc="upper left", bbox_to_anchor=(0, 0.74)
    )  # unter der 80-%-Linie
fig.tight_layout()
fig.savefig(C.FIGURES / "abb_genauigkeit.png", dpi=300)
print(f"  -> {C.FIGURES.relative_to(C.ROOT).as_posix()}/abb_genauigkeit.png")

# --- Abbildung 2: Zusammensetzung der Antworten (beantwortbare Fragen), eigener Kontext ---
d = load_runs()
a = own(d)
a = a[a.answerable == 1]
share = (
    a.groupby(["model", "condition"], observed=True)["category"]
    .value_counts(normalize=True)
    .unstack(fill_value=0)
    .reindex(columns=list(OUTCOME), fill_value=0)
    * 100
)
fig, ax = plt.subplots(figsize=(16 / 2.54, 7.5 / 2.54))
labels, ypos, y = [], [], 0
for m in C.MODELS:
    for cond in C.OWN:
        left = 0
        for cat, col in OUTCOME.items():
            v = share.loc[(m, cond), cat]
            ax.barh(
                y,
                v,
                left=left,
                height=0.7,
                color=col,
                edgecolor=SURFACE,
                linewidth=1.5,
                label=OUT_LABEL[cat] if y == 0 else None,
            )
            if v >= 8:
                ax.text(
                    left + v / 2,
                    y,
                    f"{v:.0f}",
                    ha="center",
                    va="center",
                    fontsize=7,
                    color=SURFACE if cat in ("correct", "wrong") else INK,
                )  # Kontrast auf hellen Flächen
            left += v
        labels.append(f"{C.MODEL_LABEL[m]} · {cond}")
        ypos.append(y)
        y += 1
    y += 0.5
ax.set_yticks(ypos, labels, fontsize=8)
ax.invert_yaxis()
ax.set_xlim(0, 100)
ax.set_xlabel("Anteil der Antworten auf beantwortbare Fragen (%)")
ax.legend(
    frameon=False, ncol=4, fontsize=8, loc="lower center", bbox_to_anchor=(0.45, 1.0)
)
fig.tight_layout()
fig.savefig(C.FIGURES / "abb_antwortkategorien.png", dpi=300)
print(f"  -> {C.FIGURES.relative_to(C.ROOT).as_posix()}/abb_antwortkategorien.png")
