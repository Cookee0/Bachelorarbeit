"""Gemeinsame Einstellungen für alle Auswertungsskripte.

Der Projektordner ergibt sich aus dem Ort dieser Datei (analysis/..). Er lässt
sich mit der Umgebungsvariable BA_ROOT überschreiben.
"""

import os
from pathlib import Path

ROOT = Path(os.environ.get("BA_ROOT", Path(__file__).resolve().parents[1]))

# Variante (run_all.ps1 -Variant <name>): eigener Ordner results/<name>/ statt results/, z. B. "rel"
# für die Sensitivitätsanalyse mit den wieder aufgenommenen Beziehungen. Leer = Hauptauswertung.
VARIANT = os.environ.get("BA_VARIANT", "")
MAIN = ROOT / "results"
BASE = MAIN / VARIANT

# Probelauf (run_all.ps1 -DryRun): liest dry_run.csv und schreibt alles nach dry_run/,
# damit die echten Ergebnisse unberührt bleiben.
DRY_RUN = os.environ.get("BA_DRY_RUN") == "1"
OUT = BASE / "dry_run" if DRY_RUN else BASE  # Ausgaben außerhalb von tables/figures

RUNS_CSV = BASE / ("dry_run.csv" if DRY_RUN else "runs.csv")
QUESTIONS_CSV = ROOT / "questions/questions.csv"
OFFICIAL_DB = ROOT / "data/official.sqlite"  # Grundlage für single_value
GPU_LOG = ROOT / "results/gpu_log.csv"
TABLES = OUT / "tables"  # alle Auswertungstabellen (CSV + tabellen.xlsx)
FIGURES = OUT / "figures"  # Abbildungen für Kapitel 6

MODELS = ["1.7b", "4b", "8b"]
MODEL_LABEL = {"1.7b": "Qwen3-1.7B", "4b": "Qwen3-4B", "8b": "Qwen3-8B"}
OWN = ["A", "B", "C"]  # eigener Kontext (H1, H2)
SHARED_SUFFIX = "_ctx8b"  # gemeinsamer 8B-Kontext (H3)
ALL_CONDITIONS = ["A", "B", "C", "B_ctx8b", "C_ctx8b"]
N_RUNS = 5
N_QUESTIONS = 60  # 44 beantwortbar (A0–A43) + 16 unbeantwortbar (U1–U16)
EXPECTED_ROWS = 3900  # 13 Zellen Modell × Bedingung × 60 Fragen × 5 Läufe
NUM_CTX = 8192  # auf 16384 setzen, falls der Pilot das ergeben hat

# Schwellen für die KMU-Eignung (FF4); alle drei müssen erfüllt sein
THRESH_ACC = 0.80
THRESH_WRONG = 0.10
THRESH_LATENCY_S = 10.0
PENALTIES = [0, 1, 5, 10]

N_BOOT = 10_000
BOOT_SEED = 20261122
AUDIT_SEED = 20261027
