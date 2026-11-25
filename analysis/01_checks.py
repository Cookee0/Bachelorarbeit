"""Schritt 1: Ist runs.csv vollständig und sauber? Erst wenn hier alles OK ist, weiterrechnen."""

import sys

import config as C
import pandas as pd
from common import load_runs

d = load_runs()
problems, lines = [], []
log = lambda s: (print(s), lines.append(s))

log(f"Zeilen: {len(d)} (erwartet {C.EXPECTED_ROWS})")
if len(d) != C.EXPECTED_ROWS:
    problems.append("Zeilenzahl weicht ab")

dup = d.duplicated(["model", "condition", "qid", "run"]).sum()
log(f"Doppelte Antworten (Modell, Bedingung, Frage, Lauf): {dup}")
if dup:
    problems.append("Doppelte Zeilen (Pilotzeilen oder Neustart?)")

cnt = d.groupby(["model", "condition"], observed=True).size().unstack()
log(
    f"\nAntworten je Modell × Bedingung (erwartet je {C.N_QUESTIONS * C.N_RUNS} = {C.N_QUESTIONS} Fragen × "
    f"{C.N_RUNS} Läufe; 8B hat keine *_ctx8b-Zeilen, seine B/C zählen als gemeinsamer Kontext):"
)
log(cnt.to_string())
exp = C.N_QUESTIONS * C.N_RUNS
for (m, c), n in cnt.stack().dropna().items():
    if n != exp:
        problems.append(f"{m}/{c}: {n} statt {exp}")

bad_cat = set(d["category"]) - {"correct", "wrong", "error", "refusal"}
log(f"\nUnbekannte Kategorien: {bad_cat or '-'}")
if bad_cat:
    problems.append("unbekannte Kategorien")

no_hit = d["answerable_q"].isna()
mis = (
    no_hit.sum()
    + (
        ~no_hit & d["answerable"].ne(pd.to_numeric(d["answerable_q"], errors="coerce"))
    ).sum()
)
log(f"Zeilen ohne Treffer in questions.csv oder mit abweichendem 'answerable': {mis}")
if mis:
    problems.append("runs.csv passt nicht zu questions.csv")
# Unbeantwortbare Fragen haben keinen Quadranten; nur beantwortbare prüfen
no_quad = (d["answerable"].eq(1) & d["quadrant"].isna()).sum()
log(f"Beantwortbare Zeilen ohne Quadrant: {no_quad}")
if no_quad:
    problems.append("Quadrant fehlt bei beantwortbaren Fragen")

if "truncation_risk" in d:
    tr = d.groupby(["model", "condition"], observed=True)["truncation_risk"].sum()
    log(f"Zeilen mit truncation_risk: {int(tr.sum())}")
    if tr.sum():
        log(tr[tr > 0].to_string())
        problems.append("truncation_risk = True kommt vor")
log(f"Größter Prompt: {int(d.prompt_tokens.max())} Tokens (num_ctx {C.NUM_CTX})")

for col in ["tag", "digest"]:
    if col in d:
        u = d.groupby("model", observed=True)[col].nunique()
        log(f"Verschiedene '{col}' je Modell: {u.to_dict()}")
        if (u > 1).any():
            problems.append(f"mehr als ein {col} je Modell")
if "timestamp" in d:
    log(f"Zeitraum: {d.timestamp.min()} bis {d.timestamp.max()}")

log("\nKategorien je Modell × Bedingung (alle 60 Fragen):")
log(
    d.groupby(["model", "condition"], observed=True)["category"]
    .value_counts()
    .unstack(fill_value=0)
    .to_string()
)

C.TABLES.mkdir(parents=True, exist_ok=True)
(C.TABLES / "00_checks.txt").write_text(
    "\n".join(lines + ["", "PROBLEME:"] + (problems or ["keine"])), encoding="utf-8"
)
print("\nPROBLEME:", *(problems or ["keine"]), sep="\n  ")
sys.exit(1 if problems else 0)
