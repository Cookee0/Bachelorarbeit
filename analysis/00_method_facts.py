"""Schritt 0: Zahlen für das Methodikkapitel: Fragenkatalog, Datenbanken, Referenzergebnisse, Prompt-Längen, Modelle."""

import sqlite3

import config as C
import pandas as pd
from common import load_questions, load_runs, save

q = load_questions()
q["answerable"] = q["answerable"].astype(int)
q["quadrant"] = q["quadrant"].fillna(
    "unbeantwortbar"
)  # unbeantwortbare Fragen haben keinen Quadranten

print("Fragenkatalog:")
aggs = {"questions": ("qid", "size"), "single_value": ("single_value", "sum")}
cat = q.groupby("quadrant").agg(**aggs).reset_index()
cat.loc[len(cat)] = ["Summe"] + [cat[c].sum() for c in aggs]
save(cat, "m1_question_catalogue")


def ro(path):
    return sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)


dbs = {
    "official": C.ROOT / "data/official.sqlite",
    "extended": C.ROOT / "data/extended.sqlite",
}
print("Zeilen je Tabelle in beiden Datenbanken:")
rows = {}
for name, p in dbs.items():
    con = ro(p)
    for (t,) in con.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY 1"
    ):
        rows.setdefault(t, {})[name] = con.execute(
            f'SELECT count(*) FROM "{t}"'
        ).fetchone()[0]
    con.close()
tab = pd.DataFrame(rows).T.rename_axis("table").reset_index()
tab["generated_rows"] = tab.extended - tab.official
tab.loc[len(tab)] = [
    "Summe",
    tab.official.sum(),
    tab.extended.sum(),
    tab.generated_rows.sum(),
]
save(tab, "m2_database_rows")

print("Größe der Referenzergebnisse (zeigt, warum die erweiterte DB nötig ist):")
gold = []
for _, r in q[q.answerable == 1].iterrows():
    row = {"qid": r.qid}
    for name, p in dbs.items():
        con = ro(p)
        res = con.execute(r.gold_sql).fetchall()
        con.close()
        row[f"rows_{name}"] = len(res)
        row[f"distinct_rows_{name}"] = len(set(res))
    gold.append(row)
g = pd.DataFrame(gold)
save(g, "m3_gold_result_sizes")
summ = pd.DataFrame(
    [
        {
            "db": n,
            "gold_queries": len(g),
            "result_0_rows": (g[f"rows_{n}"] == 0).sum(),
            "result_1_row": (g[f"rows_{n}"] == 1).sum(),
            "result_2_rows": (g[f"rows_{n}"] == 2).sum(),
            "result_3plus_rows": (g[f"rows_{n}"] >= 3).sum(),
            "median_rows": g[f"rows_{n}"].median(),
        }
        for n in dbs
    ]
)
save(summ, "m4_gold_result_summary")

d = load_runs()
print(
    "Prompt-Länge je Modell × Bedingung (Kontextfenster-Entscheidung, Bedrohung 'Kontextlänge'):"
)
pt = (
    d.groupby(["model", "condition"], observed=True)["prompt_tokens"]
    .agg(["min", "median", "max"])
    .reset_index()
)
pt["share_of_num_ctx_max"] = pt["max"] / C.NUM_CTX
save(pt, "m5_prompt_tokens")

if {"tag", "digest"} <= set(d.columns):
    print("Modelle:")
    save(
        d.groupby("model", observed=True)[["tag", "digest"]].first().reset_index(),
        "m6_models",
    )

calls = pd.DataFrame(
    [
        {
            "own_context_calls": d.condition.isin(C.OWN).sum(),
            "shared_context_calls": d.condition.str.endswith(C.SHARED_SUFFIX).sum(),
            "total_calls": len(d),
            "gpu_hours_model_time": d.latency_s.sum() / 3600,
        }
    ]
)
save(calls, "m7_run_size")
