"""Schritt 6: Scorer-Audit (reduzierte Fassung).

Ohne Argument: Prüfbogen ziehen -> results/audit.csv
  - correct_all:  ALLE als korrekt gewerteten Antworten auf beantwortbare Fragen,
                  zusammengefasst nach Frage und SQL-Text (n_runs = Zahl der Läufe).
  - wrong_sample: 10 % der als falsch gewerteten Antworten auf beantwortbare Fragen
                  je Bedingung (mindestens 1, fester Startwert). Der automatische
                  Fehlertyp aus error_coding.csv steht nur als Lesehilfe daneben.
Mit Argument 'eval': den von Hand ausgefüllten Bogen auswerten
  -> 23_audit_rates, 24_audit_reasons, 25_audit_corrected_accuracy.

Voraussetzung: 05_errors.py ist gelaufen (results/error_coding.csv existiert).
Ein vorhandener Bogen wird nie überschrieben.
Bei einer Variante (BA_VARIANT) werden Urteile aus results/audit.csv für identische Paare aus Frage
und SQL-Text übernommen; nur die übrigen Zeilen sind noch von Hand zu bewerten.
Die Fehlertypen werden nicht von Hand validiert; eine Spalte error_type_manual in einem
älteren Bogen wird ignoriert.
"""

import sys

import config as C
import numpy as np
import pandas as pd
from common import load_questions, load_runs, save

AUDIT = C.OUT / "audit.csv"
CODING = C.OUT / "error_coding.csv"
KEY = ["model", "condition", "qid", "sql"]
VERDICTS = {"ok", "false_positive", "false_negative"}
REASONS = (
    "extra_columns | percent_vs_fraction | date_format | rounding | "
    "alternative_reading | null_handling | coincidental | other"
)

d = load_runs()
a = d[d.answerable == 1].copy()
a["model"] = a["model"].astype(str)

# --------------------------------------------------------------------------- ziehen
if len(sys.argv) == 1:
    if AUDIT.exists():
        sys.exit(
            "audit.csv existiert schon und wird nicht überschrieben (sonst gehen Bewertungen verloren)."
        )
    if not CODING.exists():
        sys.exit("error_coding.csv fehlt – zuerst 05_errors.py ausführen.")
    q = load_questions()[["qid", "question", "gold_sql"]]

    # a) korrekt: alle, nach (Frage, SQL) zusammengefasst
    cor = a[a.category == "correct"]
    corr = (
        cor.groupby(["qid", "sql"], sort=True)
        .agg(
            model=("model", lambda s: "|".join(sorted(set(s)))),
            condition=("condition", lambda s: "|".join(sorted(set(s)))),
            n_runs=("run", "size"),
            correct_official=("correct_official", "first"),
            correct_extended=("correct_extended", "first"),
        )
        .reset_index()
        .assign(part="correct_all", run="", error_type_auto="", error_flags_auto="")
    )

    # b) falsch: 10 % je Bedingung, Lauf-Ebene
    rng = np.random.default_rng(C.AUDIT_SEED)
    parts = []
    for _cond, g in a[a.category == "wrong"].groupby("condition"):
        n = max(1, round(0.10 * len(g)))
        parts.append(g.loc[rng.choice(g.index, size=n, replace=False)])
    wr = pd.concat(parts)
    coding = pd.read_csv(CODING, dtype=str, keep_default_na=False)[
        KEY + ["error_type_auto", "error_flags_auto"]
    ].drop_duplicates(KEY)
    wr = wr.merge(coding, on=KEY, how="left").fillna(
        {"error_type_auto": "", "error_flags_auto": ""}
    )
    wr = wr.assign(part="wrong_sample", n_runs=1)

    cols = [
        "part",
        "model",
        "condition",
        "qid",
        "run",
        "n_runs",
        "correct_official",
        "correct_extended",
        "error_type_auto",
        "error_flags_auto",
        "audit_verdict",
        "audit_reason",
        "note",
        "question",
        "gold_sql",
        "sql",
    ]
    s = (
        pd.concat([corr, wr[[c for c in cols if c in wr.columns]]], ignore_index=True)
        .merge(q, on="qid", how="left")
        .assign(audit_verdict="", audit_reason="", note="")
        .sort_values(["part", "condition", "qid", "model"])
    )[cols]
    if C.VARIANT and (C.MAIN / "audit.csv").exists():
        # Zeilenenden angleichen: Git (autocrlf) kann sie in den CSV-Dateien verändert haben
        norm = lambda x: x.astype(str).str.replace("\r\n", "\n")
        old = pd.read_csv(
            C.MAIN / "audit.csv", dtype=str, keep_default_na=False, encoding="utf-8-sig"
        )
        old["key"] = list(zip(old.part, old.qid, norm(old.sql)))
        old = old.drop_duplicates("key").set_index("key")
        keys = pd.Series(list(zip(s.part, s.qid, norm(s.sql))), index=s.index)
        for col in ["audit_verdict", "audit_reason", "note"]:
            s[col] = keys.map(old[col]).fillna("")
        print(
            f"  Urteile aus results/audit.csv übernommen: {(s.audit_verdict != '').sum()} "
            f"von {len(s)} Zeilen, offen: {(s.audit_verdict == '').sum()}"
        )
    s.to_csv(AUDIT, index=False, encoding="utf-8-sig")
    print(
        f"  -> {AUDIT.relative_to(C.ROOT).as_posix()}: "
        f"{len(corr)} verschiedene korrekte SQL ({corr.n_runs.sum()} Läufe), "
        f"{len(wr)} falsche Antworten"
    )
    print("  audit_verdict:     ok | false_positive | false_negative")
    print(f"  audit_reason:      {REASONS}")
    sys.exit(0)

# ------------------------------------------------------------------------ auswerten
au = pd.read_csv(AUDIT, dtype=str, keep_default_na=False, encoding="utf-8-sig")
au["audit_verdict"] = au.audit_verdict.str.strip().str.lower()
bad = ~au.audit_verdict.isin(VERDICTS)
if bad.any():
    sys.exit(
        f"{bad.sum()} Zeilen ohne gültiges audit_verdict ({', '.join(sorted(VERDICTS))})."
    )
ac, aw = au[au.part == "correct_all"], au[au.part == "wrong_sample"]
if (
    ac.audit_verdict.eq("false_negative").any()
    or aw.audit_verdict.eq("false_positive").any()
):
    sys.exit(
        "correct_all erlaubt nur ok/false_positive, wrong_sample nur ok/false_negative."
    )

# falsch positive exakt auf Lauf-Ebene zurückführen
fp_keys = set(
    map(tuple, ac.loc[ac.audit_verdict == "false_positive", ["qid", "sql"]].values)
)
a["fp"] = (
    pd.Series([(q_, s_) in fp_keys for q_, s_ in zip(a.qid, a.sql)], index=a.index)
    & a.is_correct
)
# falsch negative: Quote je Bedingung aus der Stichprobe
aw = aw.assign(fn=aw.audit_verdict.eq("false_negative"))
fnr = aw.groupby("condition").fn.mean()

rows = []
for cond in C.ALL_CONDITIONS + ["gesamt"]:
    sel = (lambda x: x) if cond == "gesamt" else (lambda x, c=cond: x[x.condition == c])
    ca, w_ = sel(a[a.is_correct]), sel(aw)
    rows.append(
        {
            "condition": cond,
            "n_correct_runs": len(ca),
            "n_correct_distinct_sql": ca[["qid", "sql"]].drop_duplicates().shape[0],
            "false_positive_runs": int(ca.fp.sum()),
            "false_positive_rate": ca.fp.mean() if len(ca) else np.nan,
            "n_wrong_sampled": len(w_),
            "false_negative": int(w_.fn.sum()),
            "false_negative_rate": w_.fn.mean() if len(w_) else np.nan,
        }
    )
save(pd.DataFrame(rows), "23_audit_rates")

reasons = (
    au[au.audit_verdict != "ok"]
    .assign(reason=lambda x: x.audit_reason.str.strip().replace("", "other"))
    .groupby(["audit_verdict", "reason"])
    .size()
    .reset_index(name="n")
    .sort_values(["audit_verdict", "n"], ascending=[True, False])
)
save(reasons, "24_audit_reasons")

# Auditkorrigierte Genauigkeit (Sensitivitätsanalyse; die Hauptauswertung bleibt unverändert)
out = []
for (m, cond), g in a.groupby(["model", "condition"]):
    n, c, w = len(g), int(g.is_correct.sum()), int(g.is_wrong.sum())
    fp, r = int(g.fp.sum()), float(fnr.get(cond, 0.0))
    out.append(
        {
            "model": m,
            "condition": cond,
            "n_answerable": n,
            "accuracy": c / n,
            "false_positive_runs": fp,
            "false_negative_rate_cond": r,
            "accuracy_audit_corrected": (c - fp + w * r) / n,
        }
    )
save(pd.DataFrame(out), "25_audit_corrected_accuracy")
print("  Danach: python 08_excel.py, damit tabellen.xlsx die Audit-Tabellen enthält.")
