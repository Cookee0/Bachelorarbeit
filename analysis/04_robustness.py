"""Schritt 4: Robustheitsprüfung. Mehrheitsentscheid über die 5 Läufe je Frage,
dann Cochran's Q über A–C und paarweise exakte McNemar-Tests mit Holm-Korrektur."""

import config as C
import pandas as pd
from common import load_runs, own, save, shared
from statsmodels.stats.contingency_tables import cochrans_q, mcnemar
from statsmodels.stats.multitest import multipletests

d = load_runs()
o = own(d)
o["level"] = o["condition"]
rows = []
for label, data in [("own", o), ("shared", shared(d))]:
    a = data[data.answerable == 1]
    # Mehrheitsentscheid: korrekt, wenn mindestens 3 von 5 Läufen korrekt sind
    mv = (
        a.groupby(["model", "level", "qid"], observed=True)["is_correct"].mean() > 0.5
    ).unstack("level")
    pair_rows = []
    for m in C.MODELS:
        x = mv.loc[m][["A", "B", "C"]].astype(int)
        q = cochrans_q(x.values)
        rows.append(
            {
                "context": label,
                "model": m,
                "test": "Cochran Q (A,B,C)",
                "statistic": q.statistic,
                "df": 2,
                "p": q.pvalue,
                "acc_majority_A": x.A.mean(),
                "acc_majority_B": x.B.mean(),
                "acc_majority_C": x.C.mean(),
            }
        )
        for s, t in [("A", "B"), ("B", "C"), ("A", "C")]:
            tab = pd.crosstab(x[s], x[t]).reindex(
                index=[0, 1], columns=[0, 1], fill_value=0
            )
            r = mcnemar(tab.values, exact=True)
            pair_rows.append(
                {
                    "context": label,
                    "model": m,
                    "test": f"McNemar {s} vs {t}",
                    "statistic": r.statistic,
                    "df": None,
                    "p": r.pvalue,
                    "only_first_correct": tab.loc[1, 0],
                    "only_second_correct": tab.loc[0, 1],
                }
            )
    # Holm über alle paarweisen Tests eines Kontexts (3 Modelle × 3 Paare)
    padj = multipletests([r["p"] for r in pair_rows], method="holm")[1]
    for r, p in zip(pair_rows, padj):
        r["p_holm"] = p
    rows += pair_rows

save(pd.DataFrame(rows), "11_robustness_cochran_mcnemar")
