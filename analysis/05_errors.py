"""Schritt 5: Fehlertypen (Kapitel 6.5).
a) error-Zeilen: SQL erneut ausführen, SQLite-Meldung speichern und automatisch grob einordnen.
b) wrong-Zeilen: Codierbogen für die manuelle Fehlertypisierung (Liu et al., 2025) anlegen."""
import re
import sqlite3
import time

import pandas as pd

import config as C
from common import load_runs, save

OFFICIAL = C.ROOT / "data/official.sqlite"


def run_sql(sql, timeout_s=30):
    con = sqlite3.connect(OFFICIAL.as_uri() + "?mode=ro", uri=True)
    deadline = time.monotonic() + timeout_s
    con.set_progress_handler(lambda: time.monotonic() > deadline, 10_000)
    try:
        con.execute(sql).fetchall()
        return ""
    except Exception as e:
        return f"{type(e).__name__}: {e}"
    finally:
        con.close()


RULES = [  # (Muster in der Meldung, Fehlertyp)
    (r"no such function", "syntax: dialect (function missing in SQLite)"),
    (r"no such column|no such table|ambiguous column", "wrong column/table (schema)"),
    (r"interrupted", "timeout"),
    (r"one statement at a time", "several statements"),
    (r"syntax error|incomplete input|unrecognized token|near \"", "syntax: other"),
]


# Funktionen/Syntax anderer Dialekte. Wird VOR der Meldung geprüft, weil SQLite z. B. bei
# DATEDIFF(day, a, b) zuerst "no such column: day" meldet und nicht "no such function".
DIALECT_SQL = re.compile(r"\b(DATEDIFF|DATEADD|DATE_PART|DATE_TRUNC|EXTRACT|YEAR|MONTH|GETDATE|NOW|ILIKE|"
                         r"TO_DATE|TO_CHAR|NVL|ISNULL|LEN)\s*\(|\bTOP\s+\d|::\s*\w+|\bINTERVAL\s+'", re.I)


def classify(sql, msg):
    if not str(sql).strip():
        return "no SQL extracted"
    if msg and DIALECT_SQL.search(sql):
        return "syntax: dialect (function missing in SQLite)"
    if not msg:
        return "runs now (check manually)"
    for pat, typ in RULES:
        if re.search(pat, msg, re.I):
            return typ
    return "other"


def dialect_function(sql, msg):
    m = re.search(r"no such function: (\w+)", msg, re.I) or DIALECT_SQL.search(sql)
    return re.sub(r"\W", "", m.group(1) if m.lastindex else m.group(0)).upper() if m else None


d = load_runs()
err = d[d.is_error].copy()
err["sql"] = err["sql"].fillna("")
err["error_message"] = [run_sql(s) if s.strip() else "" for s in err["sql"]]
err["error_type"] = [classify(s, m) for s, m in zip(err["sql"], err["error_message"])]
err["function"] = [dialect_function(q, m) if t.startswith("syntax: dialect") else None
                   for q, m, t in zip(err.sql, err.error_message, err.error_type)]
C.TABLES.mkdir(parents=True, exist_ok=True)
err[["model", "condition", "qid", "run", "error_type", "function", "error_message", "sql"]].to_csv(
    C.OUT / "error_messages.csv", index=False, encoding="utf-8")
print(f"  -> {C.OUT.relative_to(C.ROOT).as_posix()}/error_messages.csv")

summary = (err.groupby(["model", "condition", "error_type"], observed=True).size()
           .unstack("error_type", fill_value=0).reset_index())
save(summary, "12_error_types_auto")
save(err.function.value_counts().rename_axis("missing_function").reset_index(name="n"), "13_dialect_functions")

# Codierbogen für falsche Antworten auf beantwortbare Fragen (manuell ausfüllen).
# Wird nie überschrieben, damit bereits codierte Zeilen nicht verloren gehen.
sheet = C.OUT / "error_coding.csv"
if sheet.exists():
    print(f"  {sheet.name} existiert schon, wird nicht überschrieben")
else:
    wrong = d[d.is_wrong & (d.answerable == 1)]
    wrong = wrong.drop_duplicates(["model", "condition", "qid", "sql"])  # gleiche SQL nur einmal codieren
    wrong.assign(error_type="", note="")[
        ["model", "condition", "qid", "run", "correct_official", "correct_extended", "sql", "error_type", "note"]
    ].to_csv(sheet, index=False, encoding="utf-8")
    print(f"  -> {sheet.relative_to(C.ROOT).as_posix()} ({len(wrong)} verschiedene falsche SQL-Antworten); "
          "error_type: wrong_column_value | missing_code_filter | wrong_join | wrong_aggregation | other")
