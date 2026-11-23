"""Schritt 3: Effektgrößen mit Bootstrap-95-%-KI. Gezogen werden FRAGEN (nicht Läufe),
weil die 5 Läufe je Frage nicht unabhängig sind."""

import config as C
import numpy as np
import pandas as pd
from common import load_runs, own, save, shared

d = load_runs()
rng = np.random.default_rng(C.BOOT_SEED)


def boot_table(data, label):
    a = data[data.answerable == 1]
    qids = np.array(sorted(a.qid.unique()))
    Q = len(qids)
    # Zähler je Frage für jede Zelle Modell × Stufe: Matrizen (Zellen × Fragen)
    agg = a.groupby(["model", "level", "qid"], observed=True).agg(
        n=("is_correct", "size"),
        c=("is_correct", "sum"),
        w=("is_wrong", "sum"),
        e=("is_error", "sum"),
    )
    cells = sorted({(m, l) for m, l, _ in agg.index})
    M = {k: np.zeros((len(cells), Q)) for k in "ncwe"}
    qpos = {q: i for i, q in enumerate(qids)}
    cpos = {c: i for i, c in enumerate(cells)}
    for (m, l, q), row in agg.iterrows():
        for k in "ncwe":
            M[k][cpos[(m, l)], qpos[q]] = row[k]
    # Gewichte = wie oft jede Frage in einer Bootstrap-Stichprobe vorkommt
    W = rng.multinomial(Q, np.full(Q, 1 / Q), size=C.N_BOOT)  # (B × Q)
    est = {}
    for name, num, den in [
        ("accuracy", M["c"], M["n"]),
        ("wrong_rate", M["w"], M["c"] + M["w"] + M["e"]),
    ]:
        with np.errstate(invalid="ignore", divide="ignore"):
            point = num.sum(1) / den.sum(1)
            boots = (W @ num.T) / (W @ den.T)  # (B × Zellen)
        est[name] = (point, boots)

    rows = []

    def add(metric, what, point, boots):
        lo, hi = np.nanpercentile(boots, [2.5, 97.5])
        rows.append(
            {
                "context": label,
                "metric": metric,
                "estimate": what,
                "value": point,
                "ci_low": lo,
                "ci_high": hi,
            }
        )

    for metric, (point, boots) in est.items():
        for (m, l), i in cpos.items():
            add(metric, f"{m} {l}", point[i], boots[:, i])
        for m in C.MODELS:
            for x, y in [("A", "B"), ("B", "C"), ("A", "C")]:
                if (m, x) in cpos and (m, y) in cpos:
                    i, j = cpos[(m, x)], cpos[(m, y)]
                    add(
                        metric,
                        f"{m} {y}-{x} (pp)",
                        point[j] - point[i],
                        boots[:, j] - boots[:, i],
                    )
        # H3 (explorativ): Unterschied der A→C-Gewinne zwischen 8B und kleineren Modellen
        if label == "shared":
            gain = {
                m: (
                    point[cpos[(m, "C")]] - point[cpos[(m, "A")]],
                    boots[:, cpos[(m, "C")]] - boots[:, cpos[(m, "A")]],
                )
                for m in C.MODELS
            }
            for m in ["1.7b", "4b"]:
                add(
                    metric,
                    f"gain(8b) - gain({m}) (pp)",
                    gain["8b"][0] - gain[m][0],
                    gain["8b"][1] - gain[m][1],
                )
    return pd.DataFrame(rows)


o = own(d)
o["level"] = o["condition"]
res = pd.concat([boot_table(o, "own"), boot_table(shared(d), "shared")])
for c in ["value", "ci_low", "ci_high"]:
    res.loc[res.estimate.str.contains("pp"), c] *= 100  # Differenzen in Prozentpunkten
print(
    f"Bootstrap mit {C.N_BOOT} Ziehungen über {d[d.answerable == 1].qid.nunique()} Fragen"
)
save(res, "10_bootstrap_ci", round_to=3)
