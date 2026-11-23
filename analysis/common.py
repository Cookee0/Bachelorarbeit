"""Laden und Aufbereiten von runs.csv, gemeinsam für alle Python-Skripte."""

import sqlite3
import sys

import config as C
import numpy as np
import pandas as pd

CATEGORIES = ["correct", "wrong", "error", "refusal"]


def _to_bool(s: pd.Series) -> pd.Series:
    """Die Harness schreibt True/False/'' als Text; leer heißt: nicht bewertet (= False)."""
    return (
        s.astype(str)
        .str.strip()
        .str.lower()
        .map({"true": True, "1": True})
        .fillna(False)
        .astype(bool)
    )


def _single_value(gold_sql) -> int:
    """1, wenn das Gold-SQL auf official.sqlite genau einen Wert liefert (1 Zeile × 1 Spalte)."""
    if not isinstance(gold_sql, str) or not gold_sql.strip():
        return 0  # unbeantwortbare Fragen haben kein Gold-SQL
    con = sqlite3.connect(C.OFFICIAL_DB.as_uri() + "?mode=ro", uri=True)
    try:
        rows = con.execute(gold_sql).fetchall()
    finally:
        con.close()
    return int(len(rows) == 1 and len(rows[0]) == 1)


def load_questions() -> pd.DataFrame:
    """questions.csv; die Frage-ID heißt dort 'ID', in runs.csv 'qid'.
    single_value wird aus dem Gold-SQL berechnet, nicht aus der Datei gelesen."""
    q = pd.read_csv(
        C.QUESTIONS_CSV,
        dtype={"ID": str, "qid": str},
        keep_default_na=False,
        na_values=[""],
    )
    q = q.rename(columns={"ID": "qid"})
    q["single_value"] = q["gold_sql"].map(_single_value)
    return q


def load_runs() -> pd.DataFrame:
    d = pd.read_csv(
        C.RUNS_CSV,
        dtype={"qid": str, "model": str, "condition": str, "context_source": str},
        keep_default_na=False,
        na_values=[""],
    )
    q = load_questions()

    need = {
        "model",
        "condition",
        "qid",
        "answerable",
        "run",
        "category",
        "latency_s",
        "prompt_tokens",
        "output_tokens",
        "correct_official",
        "correct_extended",
        "sql",
    }
    missing = need - set(d.columns)
    if missing:
        sys.exit(f"runs.csv: Spalten fehlen: {sorted(missing)}")
    qneed = {"qid", "quadrant", "answerable", "gold_sql"}
    if qneed - set(q.columns):
        sys.exit(f"questions.csv: Spalten fehlen: {sorted(qneed - set(q.columns))}")

    d["model"] = d["model"].str.lower()
    d["category"] = d["category"].str.strip().str.lower()
    d["answerable"] = d["answerable"].astype(int)
    d["run"] = d["run"].astype(int)
    for col in ["correct_official", "correct_extended", "truncation_risk"]:
        if col in d:
            d[col] = _to_bool(d[col])
    for col in ["latency_s", "prompt_tokens", "output_tokens"]:
        d[col] = pd.to_numeric(d[col], errors="coerce")

    q = q[["qid", "quadrant", "single_value", "answerable"]].rename(
        columns={"answerable": "answerable_q"}
    )
    d = d.merge(q, on="qid", how="left", validate="many_to_one")

    for c in CATEGORIES:
        d[f"is_{c}"] = d["category"].eq(c)
    d["level"] = d["condition"].str.replace(C.SHARED_SUFFIX, "", regex=False)
    d["model"] = pd.Categorical(d["model"], C.MODELS, ordered=True)
    return d


def own(d):
    """Läufe mit eigenem Kontext (H1, H2): Bedingungen A, B, C."""
    return d[d["condition"].isin(C.OWN)].copy()


def shared(d):
    """Läufe mit gemeinsamem 8B-Kontext (H3): A für alle, B/C des 8B, B_ctx8b/C_ctx8b für 1.7B und 4B."""
    m = (
        d["condition"].eq("A")
        | d["condition"].str.endswith(C.SHARED_SUFFIX)
        | (d["model"].astype(str).eq("8b") & d["condition"].isin(["B", "C"]))
    )
    return d[m].copy()


def cell_metrics(g: pd.DataFrame) -> pd.Series:
    """Alle Kennzahlen für eine Zelle Modell × Bedingung."""
    a, u = g[g.answerable == 1], g[g.answerable == 0]
    n_a = len(a)
    c, w, e, r = (a[f"is_{k}"].sum() for k in CATEGORIES)
    out = {
        "n_answerable": n_a,
        "accuracy": c / n_a if n_a else np.nan,  # Test-Suite-Genauigkeit
        "accuracy_official_only": a["correct_official"].mean() if n_a else np.nan,
        "wrong_rate": w / (c + w + e)
        if (c + w + e)
        else np.nan,  # falsch / (korrekt+falsch+Fehler)
        "wrong_rate_all": w / n_a if n_a else np.nan,  # falsch / alle beantwortbaren
        "error_rate": e / n_a if n_a else np.nan,
        "unnecessary_refusal_rate": r / n_a if n_a else np.nan,
        "n_unanswerable": len(u),
        "correct_refusal_rate": u["is_refusal"].mean() if len(u) else np.nan,
        "unanswerable_sql_rate": u["is_wrong"].mean()
        if len(u)
        else np.nan,  # SQL statt Verweigerung
        "consistency": g.groupby("qid")["category"]
        .nunique()
        .eq(1)
        .mean(),  # gleiche Kategorie in allen Läufen
        "latency_median_s": g["latency_s"].median(),
        "latency_p90_s": g["latency_s"].quantile(0.9),
        "prompt_tokens_median": g["prompt_tokens"].median(),
        "prompt_tokens_max": g["prompt_tokens"].max(),
        "output_tokens_median": g["output_tokens"].median(),
    }
    # Strafpunktwert nach TrustSQL: +1 richtiges Ergebnis (bei unbeantwortbaren Fragen = Verweigerung),
    # 0 unnötige Verweigerung, -c falsch oder Fehler; geteilt durch alle Antworten der Zelle
    good = (g.answerable.eq(1) & g.is_correct) | (g.answerable.eq(0) & g.is_refusal)
    bad = ~good & ~(g.answerable.eq(1) & g.is_refusal)
    for pen in C.PENALTIES:
        out[f"penalty_c{pen}"] = (good.sum() - pen * bad.sum()) / len(g)
    out["sme_suitable"] = bool(
        out["accuracy"] >= C.THRESH_ACC
        and out["wrong_rate"] <= C.THRESH_WRONG
        and out["latency_median_s"] <= C.THRESH_LATENCY_S
    )
    return pd.Series(out)


def by_cell(d, keys=("model", "condition")):
    return (
        d.groupby(list(keys), observed=True)
        .apply(cell_metrics, include_groups=False)
        .reset_index()
    )


def save(df: pd.DataFrame, name: str, round_to=4):
    C.TABLES.mkdir(parents=True, exist_ok=True)
    df = df.round(round_to)
    df.to_csv(C.TABLES / f"{name}.csv", index=False, encoding="utf-8")
    print(f"  -> {C.TABLES.relative_to(C.ROOT).as_posix()}/{name}.csv")
    return df
