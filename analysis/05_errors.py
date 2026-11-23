"""Schritt 5: Fehlertypen, automatisch.

a) error-Zeilen: SQL auf official.sqlite erneut ausführen, SQLite-Meldung speichern und
   einordnen (Syntax/Dialekt, halluzinierte Tabelle/Spalte, Spalte an falscher Tabelle, ...).
b) wrong-Zeilen (beantwortbar): Vergleich mit dem Gold-SQL (falscher Join, fehlende Tabelle,
   fehlender Code-Filter, falscher Filterwert, falsche Aggregation, falsche Ausgabespalten).
c) Für jede Zeile mit SQL: Anzahl halluzinierter Tabellen/Spalten (statisch, alle statt nur
   der ersten, die SQLite meldet).

Ergebnisse werden als zusätzliche Spalten an runs.csv angehängt (vorher einmalig Sicherung
results/runs_backup_before_errors.csv). Erneutes Ausführen ersetzt nur diese Spalten.
Manuelle Codes in error_coding.csv (Spalte error_type) haben Vorrang vor den automatischen.
Taxonomie und Regeln: error_taxonomy.py
"""

import shutil
import sqlite3
import time

import config as C
import pandas as pd
from common import save
from error_taxonomy import (
    CLASS,
    Schema,
    classify_error,
    classify_wrong,
    parse,
    unknown_identifiers,
)

NEW_COLS = [
    "error_class",
    "error_type",
    "n_unknown_tables",
    "n_unknown_columns",
]
# In runs.csv landen nur diese Spalten; Meldungen/Details stehen in error_messages.csv,
# Flags in error_coding.csv.
RUNS_COLS = ["error_class", "error_type", "n_unknown_tables", "n_unknown_columns"]
KEY = ["model", "condition", "qid", "sql"]


def run_sql(sql, timeout_s=30):
    con = sqlite3.connect(C.OFFICIAL_DB.as_uri() + "?mode=ro", uri=True)
    deadline = time.monotonic() + timeout_s
    con.set_progress_handler(lambda: time.monotonic() > deadline, 10_000)
    try:
        con.execute(sql).fetchall()
        return ""
    except Exception as e:
        return f"{type(e).__name__}: {e}"
    finally:
        con.close()


# Rohdaten als Text lesen, damit beim Zurückschreiben nichts umformatiert wird
raw = pd.read_csv(C.RUNS_CSV, dtype=str, keep_default_na=False)
raw = raw.drop(columns=[c for c in NEW_COLS if c in raw.columns])
q = pd.read_csv(C.QUESTIONS_CSV, dtype=str, keep_default_na=False)
gold = dict(zip(q["ID"], q["gold_sql"]))
schema = Schema(
    C.OFFICIAL_DB,
    C.ROOT / "context/reference_relationships.csv",
    [g for g in gold.values() if g.strip()],
)

msg_cache, rows = {}, []
for _, r in raw.iterrows():
    sql, cat = r["sql"], r["category"].strip().lower()
    out = dict.fromkeys(NEW_COLS, "")
    tree = parse(sql) if sql.strip() else None
    if tree is not None:
        ut, uc, wt = unknown_identifiers(tree, schema)
        out["n_unknown_tables"], out["n_unknown_columns"] = len(ut), len(uc) + len(wt)
    if cat == "error":
        if sql.strip() and sql not in msg_cache:
            msg_cache[sql] = run_sql(sql)
        msg = msg_cache.get(sql, "")
        out["error_type"], out["error_detail"] = classify_error(sql, msg, schema)
        out["error_message"] = msg
    elif cat == "wrong" and r["answerable"] == "1":
        t, flags, detail = classify_wrong(sql, gold.get(r["qid"], ""), schema)
        out["error_type"], out["error_flags"], out["error_detail"] = (
            t,
            "|".join(flags),
            detail,
        )
    elif cat == "wrong":
        out["error_type"] = "unanswerable_answered"
    if out["error_type"]:
        out["error_type_source"] = "auto"
    rows.append(out)
auto = pd.DataFrame(rows, index=raw.index)

# Codierbogen: automatische Vorschläge eintragen, manuelle Spalten nie überschreiben
sheet = C.OUT / "error_coding.csv"
wrong_mask = (raw.category.str.lower() == "wrong") & (raw.answerable == "1")
proposal = pd.concat(
    [
        raw.loc[
            wrong_mask,
            [
                "model",
                "condition",
                "qid",
                "run",
                "correct_official",
                "correct_extended",
                "sql",
            ],
        ],
        auto.loc[wrong_mask, ["error_type", "error_flags", "error_detail"]].add_suffix(
            "_auto"
        ),
    ],
    axis=1,
).drop_duplicates(KEY)
if sheet.exists():
    old = pd.read_csv(sheet, dtype=str, keep_default_na=False)
    manual = old[[c for c in KEY + ["error_type", "note"] if c in old.columns]]
    proposal = proposal.merge(manual, on=KEY, how="left").fillna("")
else:
    proposal["error_type"], proposal["note"] = "", ""
proposal.to_csv(sheet, index=False, encoding="utf-8")

# Manuelle Codes übernehmen
man = proposal[proposal.error_type.str.strip() != ""].set_index(KEY)["error_type"]
if len(man):
    keys = pd.MultiIndex.from_frame(raw[KEY])
    hit = keys.isin(man.index)
    auto.loc[hit, "error_type"] = man.reindex(keys[hit]).values
    auto.loc[hit, "error_type_source"] = "manual"
auto["error_class"] = (
    auto["error_type"]
    .map(CLASS)
    .fillna(auto["error_type"].where(auto.error_type == "", "andere"))
)

# runs.csv erweitern (einmalige Sicherung des Originals)
backup = C.OUT / "runs_backup_before_errors.csv"
if not backup.exists():
    shutil.copy2(C.RUNS_CSV, backup)
pd.concat([raw, auto[RUNS_COLS]], axis=1).to_csv(
    C.RUNS_CSV, index=False, encoding="utf-8", lineterminator="\r\n"
)
print(
    f"  -> {C.RUNS_CSV.name}: Spalten {', '.join(RUNS_COLS)} ergänzt "
    f"({(auto.error_type != '').sum()} Zeilen typisiert, davon {(auto.error_type_source == 'manual').sum()} manuell)"
)

# Ausgabetabellen
full = pd.concat(
    [raw[["model", "condition", "qid", "run", "category", "answerable", "sql"]], auto],
    axis=1,
)
err = full[full.category.str.lower() == "error"]
err[
    [
        "model",
        "condition",
        "qid",
        "run",
        "error_class",
        "error_type",
        "error_detail",
        "error_message",
        "sql",
    ]
].to_csv(C.OUT / "error_messages.csv", index=False, encoding="utf-8")

typed = full[full.error_type != ""]
save(
    typed.groupby(["model", "condition", "error_type"])
    .size()
    .unstack("error_type", fill_value=0)
    .reset_index(),
    "12_error_types_auto",
)
save(
    err[err.error_type == "syntax_dialect"]
    .error_detail.value_counts()
    .rename_axis("missing_function")
    .reset_index(name="n"),
    "13_dialect_functions",
)
w = full[full.error_flags != ""]
flags = w.assign(flag=w.error_flags.str.split("|")).explode("flag")
save(
    flags.groupby(["model", "condition", "flag"])
    .size()
    .unstack("flag", fill_value=0)
    .reset_index(),
    "14_semantic_error_flags",
)
withsql = full[full.sql.str.strip() != ""].copy()
withsql["halluc"] = (
    pd.to_numeric(withsql.n_unknown_tables, errors="coerce").fillna(0)
    + pd.to_numeric(withsql.n_unknown_columns, errors="coerce").fillna(0)
) > 0
save(
    withsql.groupby(["model", "condition"])
    .agg(n_sql=("sql", "size"), share_hallucinated=("halluc", "mean"))
    .reset_index(),
    "15_hallucination_rate",
)
