"""Automatische Fehlertaxonomie für generiertes SQL (Kapitel 6.5).

Zwei Ebenen:
  1. Ausführungsfehler (category == 'error'): Einordnung über die SQLite-Meldung plus
     statischen Schemaabgleich (welche Tabellen/Spalten gibt es wirklich?).
  2. Semantische Fehler (category == 'wrong', beantwortbar): strukturierter Vergleich
     mit dem Gold-SQL (sqlglot). Mehrere Fehler pro Abfrage möglich -> error_flags;
     error_type ist der erste Treffer in der Prioritätsreihenfolge PRIORITY_WRONG.

Die Regeln sind Heuristiken. Sie werden an einer manuell codierten Stichprobe
validiert (error_coding.csv, Spalte error_type), manuelle Codes haben Vorrang.
"""

import re
import sqlite3

import sqlglot
from sqlglot import exp

# --- Klassen und Typen ------------------------------------------------------
CLASS = {  # error_type -> error_class
    "no_sql": "kein_sql",
    "syntax_dialect": "syntax",
    "syntax_other": "syntax",
    "multiple_statements": "syntax",
    "schema_table_hallucinated": "schema",
    "schema_column_hallucinated": "schema",
    "schema_column_wrong_table": "schema",
    "schema_ambiguous_column": "schema",
    "timeout": "laufzeit",
    "runtime_other": "laufzeit",
    "runs_now": "laufzeit",
    "wrong_join": "semantik",
    "missing_table": "semantik",
    "missing_code_filter": "semantik",
    "wrong_filter_value": "semantik",
    "wrong_select_column": "semantik",
    "wrong_aggregation": "semantik",
    "wrong_projection": "semantik",
    "semantic_other": "semantik",
    "unanswerable_answered": "keine_verweigerung",
}
PRIORITY_WRONG = [
    "wrong_join",
    "missing_table",
    "missing_code_filter",
    "wrong_filter_value",
    "wrong_select_column",
    "wrong_aggregation",
    "wrong_projection",
]

DIALECT_SQL = re.compile(
    r"\b(DATEDIFF|DATEADD|DATE_PART|DATE_TRUNC|EXTRACT|YEAR|MONTH|GETDATE|NOW|ILIKE|"
    r"TO_DATE|TO_CHAR|NVL|ISNULL|LEN)\s*\(|\bTOP\s+\d|::\s*\w+|\bINTERVAL\s+'",
    re.IGNORECASE,
)
AGGS = (exp.Count, exp.Sum, exp.Avg, exp.Min, exp.Max)


# --- Schema ----------------------------------------------------------------
class Schema:
    def __init__(self, db_path, relationships_csv=None, gold_sqls=()):
        con = sqlite3.connect(db_path.as_uri() + "?mode=ro", uri=True)
        try:
            tables = [
                r[0]
                for r in con.execute(
                    "select name from sqlite_master where type='table'"
                )
            ]
            self.cols = {
                t.lower(): {
                    r[1].lower() for r in con.execute(f'pragma table_info("{t}")')
                }
                for t in tables
            }
        finally:
            con.close()
        self.all_cols = set().union(*self.cols.values())
        # gültige Join-Paare: Referenzbeziehungen + alles, was im Gold-SQL vorkommt
        self.joins = set()
        if relationships_csv is not None:
            import csv

            with open(relationships_csv, encoding="utf-8") as f:
                for r in csv.DictReader(f):
                    for a, b in zip(
                        r["from_columns"].split(","), r["to_columns"].split(",")
                    ):
                        self._add_join(r["from_table"], a, r["to_table"], b)
        for g in gold_sqls:
            p = parse(g)
            if p is not None:
                for pair in join_pairs(p):
                    self.joins.add(pair)

    def _add_join(self, t1, c1, t2, c2):
        a, b = (
            (t1.strip().lower(), c1.strip().lower()),
            (t2.strip().lower(), c2.strip().lower()),
        )
        self.joins.add(frozenset([a, b]))


def parse(sql):
    try:
        return sqlglot.parse_one(sql, read="sqlite")
    except Exception:
        return None


def _alias_map(tree):
    """Alias/Name -> Basistabelle (klein geschrieben); CTEs/Subqueries werden ausgelassen."""
    ctes = {c.alias_or_name.lower() for c in tree.find_all(exp.CTE)}
    m = {}
    for t in tree.find_all(exp.Table):
        name = t.name.lower()
        if name in ctes:
            continue
        m[t.alias_or_name.lower()] = name
        m[name] = name
    return m, ctes


def tables(tree):
    m, _ctes = _alias_map(tree)
    return set(m.values())


def unknown_identifiers(tree, schema):
    """Statischer Abgleich: (unbekannte Tabellen, unbekannte Spalten, Spalten an falscher Tabelle).
    SQLite meldet nur den ersten Fehler; hier werden alle gezählt."""
    m, _ctes = _alias_map(tree)
    unk_t = {t for t in set(m.values()) if t not in schema.cols}
    select_aliases = {a.alias.lower() for a in tree.find_all(exp.Alias)}
    unk_c, wrong_t = set(), set()
    for c in tree.find_all(exp.Column):
        name = c.name.lower()
        if not name or name == "*" or name in select_aliases:
            continue
        q = c.table.lower()
        if q and q in m:
            t = m[q]
            if t in schema.cols and name not in schema.cols[t]:
                (wrong_t if name in schema.all_cols else unk_c).add(f"{t}.{name}")
        elif not q and name not in schema.all_cols:
            unk_c.add(name)
    return unk_t, unk_c, wrong_t


def join_pairs(tree):
    """Spaltenpaare aus Gleichheitsbedingungen in JOIN ... ON, aufgelöst auf Basistabellen."""
    m, _ = _alias_map(tree)
    pairs = set()
    for j in tree.find_all(exp.Join):
        on = j.args.get("on")
        if on is None:
            continue
        for eq in on.find_all(exp.EQ):
            l, r = eq.left, eq.right
            if (
                isinstance(l, exp.Column)
                and isinstance(r, exp.Column)
                and l.table
                and r.table
            ):
                tl, tr = m.get(l.table.lower()), m.get(r.table.lower())
                if tl and tr and tl != tr:
                    pairs.add(frozenset([(tl, l.name.lower()), (tr, r.name.lower())]))
    return pairs


def literal_filters(tree):
    """{spaltenname: {literale}} aus WHERE/ON (col = 'x', col IN (...))."""
    out = {}
    for node in tree.find_all(exp.EQ, exp.In):
        col = node.this if isinstance(node, exp.In) else node.left
        vals = node.expressions if isinstance(node, exp.In) else [node.right]
        if (
            isinstance(col, exp.Column)
            and vals
            and all(isinstance(v, exp.Literal) for v in vals)
        ):
            out.setdefault(col.name.lower(), set()).update(
                str(v.this).strip().lower() for v in vals
            )
    return out


def agg_signature(tree):
    funcs = sorted({type(a).__name__ for a in tree.find_all(*AGGS)})
    sel = tree if isinstance(tree, exp.Select) else tree.find(exp.Select)
    group = sel.args.get("group") if sel is not None else None
    gcols = (
        sorted({c.name.lower() for c in group.find_all(exp.Column)}) if group else []
    )
    return funcs, gcols


def select_columns(tree):
    """Spaltennamen, die in der äußersten SELECT-Liste verwendet werden (ohne Aliasnamen)."""
    sel = tree if isinstance(tree, exp.Select) else tree.find(exp.Select)
    if sel is None:
        return set()
    return {
        c.name.lower()
        for e in sel.expressions
        for c in e.find_all(exp.Column)
        if c.name
    }


def n_output_columns(tree):
    sel = tree if isinstance(tree, exp.Select) else tree.find(exp.Select)
    if sel is None or any(isinstance(e, exp.Star) for e in sel.expressions):
        return None
    return len(sel.expressions)


# --- Klassifikation ---------------------------------------------------------
def classify_error(sql, msg, schema):
    """Ausführungsfehler -> (error_type, detail)."""
    sql = str(sql or "")
    if not sql.strip():
        return "no_sql", ""
    if msg and DIALECT_SQL.search(sql):
        m = re.search(
            r"no such function: (\w+)", msg, re.IGNORECASE
        ) or DIALECT_SQL.search(sql)
        return "syntax_dialect", re.sub(
            r"\W", "", m.group(1) if m.lastindex else m.group(0)
        ).upper()
    if not msg:
        return "runs_now", ""
    if re.search(r"no such function", msg, re.IGNORECASE):
        return "syntax_dialect", re.search(
            r"no such function: (\w+)", msg, re.IGNORECASE
        ).group(1).upper()
    if m := re.search(r"no such table: (\S+)", msg, re.IGNORECASE):
        return "schema_table_hallucinated", m.group(1)
    if m := re.search(r"no such column: (\S+)", msg, re.IGNORECASE):
        name = m.group(1).split(".")[-1].lower()
        return (
            "schema_column_wrong_table"
            if name in schema.all_cols
            else "schema_column_hallucinated"
        ), m.group(1)
    if re.search(r"ambiguous column", msg, re.IGNORECASE):
        return "schema_ambiguous_column", msg.split(":")[-1].strip()
    if re.search(r"interrupted", msg, re.IGNORECASE):
        return "timeout", ""
    if re.search(r"one statement at a time", msg, re.IGNORECASE):
        return "multiple_statements", ""
    if re.search(
        r"syntax error|incomplete input|unrecognized token|near \"", msg, re.IGNORECASE
    ):
        return "syntax_other", msg.split(":", 1)[-1].strip()
    return "runtime_other", msg


def classify_wrong(sql, gold_sql, schema):
    """Semantischer Fehler (läuft, aber falsches Ergebnis) -> (error_type, flags, detail)."""
    p, g = parse(sql), parse(gold_sql)
    if p is None or g is None:
        return "semantic_other", [], "nicht parsebar"
    flags, detail = [], []

    bad = [pair for pair in join_pairs(p) if pair not in schema.joins]
    if bad:
        flags.append("wrong_join")
        # sortiert, weil join_pairs() ein Set liefert (Reihenfolge sonst je Lauf zufällig)
        detail += sorted("=".join(f"{t}.{c}" for t, c in sorted(pr)) for pr in bad)

    miss = tables(g) - tables(p)
    if miss:
        flags.append("missing_table")
        detail.append("fehlt: " + ",".join(sorted(miss)))

    gf, pf = literal_filters(g), literal_filters(p)
    code_missing = [c for c in gf if c.endswith("_code") and c not in pf]
    if code_missing:
        flags.append("missing_code_filter")
        detail.append("Code-Filter: " + ",".join(code_missing))
    diff_vals = [c for c in gf if c in pf and gf[c] != pf[c]]
    if diff_vals:
        flags.append("wrong_filter_value")
        detail += [f"{c}: {sorted(pf[c])} statt {sorted(gf[c])}" for c in diff_vals]

    sg, sp = select_columns(g), select_columns(p)
    if sg and sp and sg != sp:
        flags.append("wrong_select_column")
        detail.append(
            "Spalten: "
            + ",".join(sorted(sp - sg))
            + " statt "
            + ",".join(sorted(sg - sp))
        )

    if agg_signature(g) != agg_signature(p):
        flags.append("wrong_aggregation")

    ng, np_ = n_output_columns(g), n_output_columns(p)
    if ng is not None and np_ is not None and ng != np_:
        flags.append("wrong_projection")
        detail.append(f"{np_} statt {ng} Spalten")

    etype = next((f for f in PRIORITY_WRONG if f in flags), "semantic_other")
    return etype, flags, "; ".join(detail)
