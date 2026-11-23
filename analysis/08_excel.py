"""Schritt 8 (zuletzt): Alle Tabellen in eine Excel-Datei (zum Kopieren nach Word).
Läuft nach allen anderen Skripten, damit auch Bootstrap, Robustheit, Fehlertypen,
R-Modelle (2*_*.csv) und der Korrekturaufwand (effort.csv) enthalten sind."""
import pandas as pd

import config as C

files = sorted(C.TABLES.glob("*.csv"))
effort = C.OUT / "effort.csv"
if effort.exists():
    files.append(effort)

target = C.TABLES / "tabellen.xlsx"
try:
    with pd.ExcelWriter(target) as xw:
        for f in files:
            pd.read_csv(f).to_excel(xw, sheet_name=f.stem[:31], index=False)
    print(f"  -> {target.relative_to(C.ROOT).as_posix()} ({len(files)} Tabellen)")
except ImportError:
    print("  (openpyxl fehlt: pip install openpyxl, dann entsteht auch tabellen.xlsx)")
