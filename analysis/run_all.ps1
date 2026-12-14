# Gesamte Auswertung in der richtigen Reihenfolge. Aufruf im Projektordner:
#   .\.venv\Scripts\Activate.ps1; .\analysis\run_all.ps1
# Probelauf auf results\dry_run.csv (Ausgaben nach results\dry_run\, echte Ergebnisse bleiben unberührt):
#   .\analysis\run_all.ps1 -DryRun
# Variante mit eigenem Ordner (liest und schreibt nur in results\rel\, z. B. Sensitivitätsanalyse):
#   .\analysis\run_all.ps1 -Variant rel
param([switch]$DryRun, [string]$Variant = "")
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
$out = "results"
# Nur der Parameter zählt, nicht ein in der Sitzung noch gesetztes BA_VARIANT (z. B. vom Audit)
$oldVariant = $env:BA_VARIANT
if ($Variant) {
    $out = "results\$Variant"
    if (-not (Test-Path "..\$out" -PathType Container)) {
        Write-Host "Variante '$Variant' nicht gefunden: $out fehlt." -ForegroundColor Red
        exit 1
    }
    Write-Host "VARIANTE '$Variant': Ein- und Ausgaben in $out" -ForegroundColor Yellow
}
$env:BA_VARIANT = $Variant         # wird von config.py und models.R gelesen
if ($DryRun) {
    $env:BA_DRY_RUN = "1"          # wird von config.py, models.R und effort.py gelesen
    Write-Host "PROBELAUF: Eingabe $out\dry_run.csv, Ausgaben nach $out\dry_run" -ForegroundColor Yellow
    $out = "$out\dry_run"
}

# Führt einen Schritt aus und bricht ab, wenn er mit einem Fehler endet. Nötig, weil
# $ErrorActionPreference nur für PowerShell-Befehle gilt, nicht für python/Rscript.
function Invoke-Step {
    param([string]$Exe, [string]$Script)
    # Warnungen auf stderr (z. B. RuntimeWarning, R-message()) sollen nicht abbrechen;
    # maßgeblich ist allein der Exit-Code
    $ErrorActionPreference = "Continue"
    & $Exe $Script
    if ($LASTEXITCODE -ne 0) {
        Write-Host "Abbruch: '$Exe $Script' endete mit Exit-Code $LASTEXITCODE. Spätere Schritte wurden nicht ausgeführt." -ForegroundColor Red
        exit 1
    }
}

try {
    $ErrorActionPreference = "Continue"; python 01_checks.py; $ErrorActionPreference = "Stop"
    if ($LASTEXITCODE -ne 0) {
        # Im Probelauf weichen Zeilenzahl usw. zwangsläufig ab; nur warnen und weitermachen
        if ($DryRun) { Write-Host "Datenprüfung meldet Probleme (im Probelauf erwartet) – weiter." -ForegroundColor Yellow }
        else { Write-Host "Datenprüfung meldet Probleme – erst klären, dann weiter." -ForegroundColor Red; exit 1 }
    }
    Invoke-Step python 00_method_facts.py
    Invoke-Step python 02_descriptives.py
    Invoke-Step python 05_errors.py
    Invoke-Step Rscript models.R
    Invoke-Step python 07_figures.py   # nach models.R: braucht 2*_marginal_probs.csv
    # Korrekturaufwand nur für die Hauptauswertung: Die Prüfprotokolle beschreiben checked\, nicht checked_<Variante>\
    if (-not $Variant) { Invoke-Step python ..\src\effort.py }
    Invoke-Step python 08_excel.py   # zuletzt, damit tabellen.xlsx alle Tabellen enthält
    Write-Host "Fertig. Tabellen: $out\tables, Abbildungen: $out\figures" -ForegroundColor Green
}
finally {
    # Variable wieder entfernen, sonst wäre auch der nächste normale Lauf in dieser Sitzung ein Probelauf
    Remove-Item Env:\BA_DRY_RUN -ErrorAction SilentlyContinue
    $env:BA_VARIANT = $oldVariant
}
# Audit separat: python 06_audit.py  (Stichprobe ziehen), nach dem Ausfüllen: python 06_audit.py eval
# Audit einer Variante: vorher $env:BA_VARIANT = "rel" setzen, danach Remove-Item Env:\BA_VARIANT