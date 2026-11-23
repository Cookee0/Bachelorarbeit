"""Korrekturaufwand je Modell × Artefakt (Kapitel 6.1), angepasst an die tatsächliche Repo-Struktur:
- Prüfprotokolle: context/<modell>/B_review.csv, C_review.csv (Prüfanweisung 8.1)
- Prüfzeiten:     context/review.csv (Modell, Artefakt, Gesamtdauer in min)
- Kontexte:       context/<modell>/raw/*_raw.*, context/<modell>/checked/*_checked.*
                  (alte Ablage direkt in context/<modell>/ wird ebenfalls gefunden)

Änderungen gegenüber Setup Guide §10g:
- syntax-Zeilen zählen nicht als Einheiten (Prüfanweisung Schritt 6), werden aber separat gezählt
- Abdeckung B zählt verschiedene Tabelle.Spalte-Paare (doppelt beschriebene Spalten nur einmal),
  N_COLUMNS kommt direkt aus official.sqlite statt von Hand
- Abdeckung C gleicht überlebende Beziehungen mit den Referenzbeziehungen ab (Tabellenpaar),
  statt nur Beziehungszeilen zu zählen; nicht passende Beziehungen werden extra ausgewiesen
- Bearbeitungsdistanz mit autojunk=False (sonst verzerrt difflib bei langen Texten)
"""

import difflib
import os
import re
import sqlite3
import sys

import pandas as pd

from db import DBS, ROOT

MODELS = ["1.7b", "4b", "8b"]
ACTIONS = ["keep", "correct", "delete", "unverifiable"]


def find(model, *names):
    for n in names:
        for p in [ROOT / "context" / model / n]:
            if p.exists():
                return p
    sys.exit(f"Nicht gefunden für {model}: {names}")


def ddl_columns():
    con = sqlite3.connect(DBS["official"].as_uri() + "?mode=ro", uri=True)
    ts = [
        t
        for (t,) in con.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
        )
    ]
    cols = {
        (t.lower(), r[1].lower())
        for t in ts
        for r in con.execute(f'PRAGMA table_info("{t}")')
    }
    con.close()
    return cols


def reference_pairs():
    r = pd.read_csv(ROOT / "context/reference_relationships.csv")
    if "table_exists" in r:  # nur Beziehungen, deren Zieltabelle zu den 13 gehört
        r = r[r.table_exists.astype(int) == 1]
    return {frozenset((a.lower(), b.lower())) for a, b in zip(r.from_table, r.to_table)}


def rel_pair(unit, original):
    m = re.search(r"rel:\s*(\w+)\s*->\s*(\w+)", str(unit))
    if m:
        return frozenset((m.group(1).lower(), m.group(2).lower()))
    f = re.search(r"from:.*?table:\s*(\w+)", str(original), re.DOTALL)
    t = re.search(r"to:.*?table:\s*(\w+)", str(original), re.DOTALL)
    return frozenset((f.group(1).lower(), t.group(1).lower())) if f and t else None


COLS, REF = ddl_columns(), reference_pairs()
times = pd.read_csv(ROOT / "context/review.csv")
times.columns = ["model", "artefact", "minutes"][: len(times.columns)]
times["model"] = times["model"].astype(str).str.lower()

rows = []
for m in MODELS:
    for art, ext in [("B", "md"), ("C", "yaml")]:
        log = pd.read_csv(
            find(m, f"{art}_review.csv", f"{art.lower()}_review.csv"),
            keep_default_na=False,
        )
        syntax = log[log.unit_type.eq("syntax") | log.action.eq("syntax")]
        u = log.drop(syntax.index)  # echte Prüfeinheiten
        n = len(u)
        share = u.action.value_counts(normalize=True)
        surv = u[u.action != "delete"]
        raw = find(m, f"raw/{art}_raw.{ext}", f"{art}_raw.{ext}").read_text(
            encoding="utf-8"
        )
        chk = find(m, f"checked/{art}_checked.{ext}", f"{art}_checked.{ext}").read_text(
            encoding="utf-8"
        )
        row = {
            "model": m,
            "artefact": art,
            "units": n,
            "syntax_fixes": len(syntax),
            **{f"share_{a}": share.get(a, 0.0) for a in ACTIONS},
            "edit_distance": 1
            - difflib.SequenceMatcher(None, raw, chk, autojunk=False).ratio(),
            "minutes": pd.to_numeric(
                times[(times.model == m) & (times.artefact == art)].minutes,
                errors="coerce",
            ).sum(),
        }
        if art == "B":
            # Spalten-Einheiten heißen "Tabelle.Spalte"; nur nicht gelöschte, die im DDL vorkommen
            cols = u[(u.unit_type == "column") & (u.action != "delete")].unit
            ok = {
                p
                for p in (tuple(x.strip().lower().split(".", 1)) for x in cols)
                if p in COLS
            }
            row.update(
                coverage=len(ok) / len(COLS), covered=len(ok), reference=len(COLS)
            )
        else:
            pairs = [
                rel_pair(x, o)
                for x, o in zip(
                    surv[surv.unit_type == "relationship"].unit,
                    surv[surv.unit_type == "relationship"].original,
                )
            ]
            hit = {p for p in pairs if p in REF}
            row.update(
                coverage=len(hit) / len(REF),
                covered=len(hit),
                reference=len(REF),
                relationships_kept=len(pairs),
                relationships_not_in_reference=sum(p not in REF for p in pairs),
            )
        unv = u[u.action == "unverifiable"]
        if "posthoc_correct" in u and len(unv):
            v = pd.to_numeric(unv.posthoc_correct, errors="coerce")
            row.update(inference_hit_rate=v.mean(), posthoc_missing=int(v.isna().sum()))
        rows.append(row)

out = pd.DataFrame(rows).round(3)
# Probelauf (run_all.ps1 -DryRun): nach results/dry_run/ schreiben, echte Ergebnisse nicht anfassen
out_dir = ROOT / (
    "results/dry_run" if os.environ.get("BA_DRY_RUN") == "1" else "results"
)
out_dir.mkdir(parents=True, exist_ok=True)
out.to_csv(out_dir / "effort.csv", index=False)
print(f"  -> {out_dir.relative_to(ROOT).as_posix()}/effort.csv")
print(out.to_string(index=False))
print(f"\nN_COLUMNS = {len(COLS)}, Referenzbeziehungen = {len(REF)}")
