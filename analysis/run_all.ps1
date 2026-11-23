# Gesamte Auswertung in der richtigen Reihenfolge. Aufruf im Projektordner:
#   .\.venv\Scripts\Activate.ps1; .\analysis\run_all.ps1
# Probelauf auf results\dry_run.csv (Ausgaben nach results\dry_run\, echte Ergebnisse bleiben unberührt):
#   .\analysis\run_all.ps1 -DryRun
param([switch]$DryRun)
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
$out = "results"
if ($DryRun) {
    $env:BA_DRY_RUN = "1"          # wird von config.py, models.R und effort.py gelesen
    $out = "results\dry_run"
    Write-Host "PROBELAUF: Eingabe results\dry_run.csv, Ausgaben nach $out" -ForegroundColor Yellow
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
    Invoke-Step python 03_bootstrap.py
    Invoke-Step python 04_robustness.py
    Invoke-Step python 05_errors.py
    Invoke-Step python 07_figures.py
    Invoke-Step Rscript models.R
    Invoke-Step python ..\src\effort.py
    Invoke-Step python 08_excel.py   # zuletzt, damit tabellen.xlsx alle Tabellen enthält
    Write-Host "Fertig. Tabellen: $out\tables, Abbildungen: $out\figures" -ForegroundColor Green
}
finally {
    # Variable wieder entfernen, sonst wäre auch der nächste normale Lauf in dieser Sitzung ein Probelauf
    Remove-Item Env:\BA_DRY_RUN -ErrorAction SilentlyContinue
}
# Audit separat: python 06_audit.py  (Stichprobe ziehen), nach dem Ausfüllen: python 06_audit.py eval