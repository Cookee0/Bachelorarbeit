"""Schritt 6: Scorer-Audit.
Ohne Argument: Stichprobe ziehen (10 % korrekt + 10 % falsch je Bedingung, mindestens 1) -> results/audit.csv.
Mit Argument 'eval': die von Hand ausgefüllte audit.csv auswerten (Fehlerquoten, auditkorrigierte Genauigkeit).
"""

import sys

import config as C
import numpy as np
import pandas as pd
from common import load_runs, save

AUDIT = C.ROOT / "results/audit.csv"
d = load_runs()
a = d[d.answerable == 1]

if len(sys.argv) == 1:
    if AUDIT.exists():
        sys.exit(
            "audit.csv existiert schon und wird nicht überschrieben (sonst gehen Bewertungen verloren)."
        )
    rng = np.random.default_rng(C.AUDIT_SEED)
    parts = []
    for (cond, cat), g in a[a.category.isin(["correct", "wrong"])].groupby(
        ["condition", "category"]
    ):
        n = max(1, round(0.10 * len(g)))
        parts.append(g.loc[rng.choice(g.index, size=n, replace=False)])
    s = pd.concat(parts).sort_values(["condition", "category", "model", "qid"])
    s.assign(audit_verdict="", audit_reason="")[
        [
            "model",
            "condition",
            "qid",
            "run",
            "category",
            "correct_official",
            "correct_extended",
            "sql",
            "audit_verdict",
            "audit_reason",
        ]
    ].to_csv(AUDIT, index=False, encoding="utf-8")
    print(f"  -> results/audit.csv mit {len(s)} Antworten")
    print("  audit_verdict: ok | false_positive | false_negative")
    print(
        "  audit_reason (bei false_negative): extra_columns | percent_vs_fraction | "
        "alternative_reading | null_handling | other"
    )
    sys.exit(0)

# --- Auswertung ---
au = pd.read_csv(AUDIT, dtype={"qid": str}, keep_default_na=False)
if (au.audit_verdict == "").any():
    sys.exit(f"Noch {(au.audit_verdict == '').sum()} Zeilen ohne audit_verdict.")
fp = au[au.category == "correct"].audit_verdict.eq("false_positive")
fn = au[au.category == "wrong"].audit_verdict.eq("false_negative")
rates = pd.DataFrame(
    [
        {
            "n_correct_sampled": len(fp),
            "false_positive_rate": fp.mean(),
            "n_wrong_sampled": len(fn),
            "false_negative_rate": fn.mean(),
        }
    ]
)
save(rates, "14_audit_rates")
save(
    au[au.audit_verdict == "false_negative"]
    .audit_reason.value_counts()
    .rename_axis("reason")
    .reset_index(name="n"),
    "15_audit_reasons",
)

# Auditkorrigierte Genauigkeit (Sensitivitätsanalyse): Fehlerquoten je Bedingung auf alle Antworten übertragen
au["misscored"] = (
    au.category.eq("correct") & au.audit_verdict.eq("false_positive")
) | (au.category.eq("wrong") & au.audit_verdict.eq("false_negative"))
per = au.groupby(["condition", "category"]).misscored.mean().unstack(fill_value=0)
rows = []
for (m, cond), g in a.groupby(["model", "condition"], observed=True):
    n, c, w = len(g), g.is_correct.sum(), g.is_wrong.sum()
    fpr = per.loc[cond].get("correct", 0) if cond in per.index else 0
    fnr = per.loc[cond].get("wrong", 0) if cond in per.index else 0
    rows.append(
        {
            "model": m,
            "condition": cond,
            "accuracy": c / n,
            "accuracy_audit_corrected": (c * (1 - fpr) + w * fnr) / n,
        }
    )
save(pd.DataFrame(rows), "16_audit_corrected_accuracy")
