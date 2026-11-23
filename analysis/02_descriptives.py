"""Schritt 2: Deskriptive Kennzahlen je Modell × Bedingung."""

import config as C
import pandas as pd
from common import by_cell, load_runs, save, shared

d = load_runs()
ans = d[d.answerable == 1]

print("Haupttabelle (alle 5 Bedingungen):")
main = save(by_cell(d), "01_metrics_by_model_condition")

print("Kompakte Tabelle für den Text (eigener Kontext):")
cols = [
    "model",
    "condition",
    "accuracy",
    "wrong_rate",
    "wrong_rate_all",
    "error_rate",
    "unnecessary_refusal_rate",
    "correct_refusal_rate",
    "latency_median_s",
    "sme_suitable",
]
save(main[main.condition.isin(C.OWN)][cols], "02_main_own_context")

print("Gemeinsamer Kontext (H3):")
sh = shared(d)
sh["condition"] = sh["level"]
save(by_cell(sh)[cols], "03_main_shared_context")

print("Genauigkeit je Quadrant:")
quad = (
    ans.groupby(["model", "condition", "quadrant"], observed=True)["is_correct"]
    .mean()
    .unstack("quadrant")
    .reset_index()
)
save(quad, "04_accuracy_by_quadrant")

print("Sensitivität: ohne Fragen mit Einzelwert-Ergebnis:")
sens = (
    ans.groupby(["model", "condition"], observed=True)["is_correct"]
    .mean()
    .rename("accuracy_all")
    .to_frame()
    .join(
        ans[ans.single_value == 0]
        .groupby(["model", "condition"], observed=True)["is_correct"]
        .mean()
        .rename("accuracy_without_single_value")
    )
    .reset_index()
)
sens["n_questions_without_single_value"] = ans[ans.single_value == 0].qid.nunique()
save(sens, "06_sensitivity_single_value")

print("FF4 – KMU-Eignung (alle drei Schwellen):")
ff4 = main[["model", "condition", "accuracy", "wrong_rate", "latency_median_s"]].copy()
ff4["acc_ok"] = ff4.accuracy >= C.THRESH_ACC
ff4["wrong_ok"] = ff4.wrong_rate <= C.THRESH_WRONG
ff4["latency_ok"] = ff4.latency_median_s <= C.THRESH_LATENCY_S
ff4["suitable"] = ff4[["acc_ok", "wrong_ok", "latency_ok"]].all(axis=1)
save(ff4, "07_ff4_thresholds")

print("Strafpunktwert (TrustSQL):")
save(
    main[["model", "condition"] + [f"penalty_c{p}" for p in C.PENALTIES]],
    "08_penalty_scores",
)

print("Ressourcen (Tokens, Latenz):")
res = (
    d.groupby(["model", "condition"], observed=True)
    .agg(
        prompt_tokens_median=("prompt_tokens", "median"),
        prompt_tokens_max=("prompt_tokens", "max"),
        output_tokens_median=("output_tokens", "median"),
        latency_median_s=("latency_s", "median"),
        latency_p90_s=("latency_s", lambda x: x.quantile(0.9)),
        gpu_minutes=("latency_s", lambda x: x.sum() / 60),
    )
    .reset_index()
)
if C.GPU_LOG.exists():
    g = pd.read_csv(C.GPU_LOG, skipinitialspace=True)
    mem_col = next(c for c in g.columns if "memory.used" in c)
    peak = pd.to_numeric(
        g[mem_col].astype(str).str.replace("MiB", "").str.strip(), errors="coerce"
    ).max()
    print(
        f"  Spitzen-VRAM laut gpu_log.csv: {peak:.0f} MiB (über den ganzen Hauptlauf)"
    )
    res["peak_vram_mib_whole_run"] = peak
save(res, "09_resources")
# tabellen.xlsx entsteht erst am Ende in 08_excel.py, damit alle Tabellen enthalten sind
