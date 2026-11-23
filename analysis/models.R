# Gemischte logistische Modelle (H1, H2 konfirmatorisch; H3 explorativ)
# Aufruf: Rscript analysis/models.R      (Pakete einmalig: install.packages(c("lme4","blme","emmeans")))
suppressPackageStartupMessages({ library(lme4); library(blme); library(emmeans) })

# Projektordner: Elternordner von analysis/ (aus dem Skriptpfad bei Rscript),
# sonst das aktuelle Arbeitsverzeichnis; überschreibbar mit BA_ROOT.
script_arg <- grep("^--file=", commandArgs(FALSE), value = TRUE)
default_root <- if (length(script_arg)) {
  dirname(dirname(normalizePath(sub("^--file=", "", script_arg[1]))))
} else getwd()
ROOT <- Sys.getenv("BA_ROOT", default_root)
# Probelauf (run_all.ps1 -DryRun): dry_run.csv lesen, nach results/dry_run/tables schreiben
DRY  <- Sys.getenv("BA_DRY_RUN") == "1"
OUT  <- file.path(ROOT, if (DRY) "results/dry_run/tables" else "results/tables")
dir.create(OUT, showWarnings = FALSE, recursive = TRUE)
log_lines <- c()
say <- function(...) { s <- paste0(...); message(s); log_lines <<- c(log_lines, s) }

d <- read.csv(file.path(ROOT, if (DRY) "results/dry_run.csv" else "results/runs.csv"),
              colClasses = c(qid = "character"))
d$model <- tolower(d$model)
a <- subset(d, answerable == 1)
a$correct <- as.integer(a$category == "correct")
a$model   <- factor(a$model, levels = c("8b", "4b", "1.7b"))   # 8B = Referenz

# Fallback-Reihenfolge wie festgelegt: default -> bobyqa -> bglmer (schwacher Normal-Prior).
# Jede Warnung gilt als Fehlschlag; die Warnung wird protokolliert, damit sie berichtet werden kann.
try_fit <- function(expr) {
  w <- character(0)
  m <- withCallingHandlers(tryCatch(expr, error = function(e) { w <<- c(w, conditionMessage(e)); NULL }),
                           warning = function(x) { w <<- c(w, conditionMessage(x)); invokeRestart("muffleWarning") })
  list(model = m, warnings = w)
}
fit <- function(f, data, name) {
  r <- try_fit(glmer(f, data = data, family = binomial))
  if (!is.null(r$model) && length(r$warnings) == 0) { say(name, ": default"); return(r$model) }
  say(name, ": default verworfen -> ", paste(r$warnings, collapse = " | "))
  r <- try_fit(glmer(f, data = data, family = binomial, control = glmerControl(optimizer = "bobyqa")))
  if (!is.null(r$model) && length(r$warnings) == 0) { say(name, ": bobyqa"); return(r$model) }
  say(name, ": bobyqa verworfen -> ", paste(r$warnings, collapse = " | "))
  r <- try_fit(bglmer(f, data = data, family = binomial, fixef.prior = normal))
  say(name, ": bglmer (Normal-Prior)", if (length(r$warnings)) paste(" – Warnungen:", paste(r$warnings, collapse = " | ")) else "")
  if (is.null(r$model)) {
    # Alle drei Versuche gescheitert (z. B. konstante Zielvariable im kleinen Probelauf)
    if (DRY) { say(name, ": kein Modell schätzbar – im Probelauf übersprungen"); return(NULL) }
    stop(name, ": kein Modell schätzbar (", paste(r$warnings, collapse = " | "), ")")
  }
  r$model
}
# Export und Kontraste nur, wenn ein Modell geschätzt werden konnte
report <- function(m, name) if (!is.null(m)) { export(m, name); contrasts_per_model(m, name) }

export <- function(m, name) {
  fe <- as.data.frame(coef(summary(m)))
  fe$term <- rownames(fe)
  fe$OR <- exp(fe$Estimate)
  fe$OR_low  <- exp(fe$Estimate - 1.96 * fe$`Std. Error`)
  fe$OR_high <- exp(fe$Estimate + 1.96 * fe$`Std. Error`)
  write.csv(fe, file.path(OUT, paste0(name, "_fixed_effects.csv")), row.names = FALSE)
  say(name, ": Random-Intercept-SD (Frage) = ", round(attr(VarCorr(m)$qid, "stddev"), 3),
      "; AIC = ", round(AIC(m), 1), "; n = ", nobs(m))
  invisible(fe)
}
contrasts_per_model <- function(m, name) {
  # Bedingungskontraste je Modell als Odds Ratios (H1a: B/A, H1b: C/B; zusätzlich C/A)
  em <- emmeans(m, ~ condition | model)
  ct <- contrast(em, method = list("B vs A" = c(-1, 1, 0), "C vs B" = c(0, -1, 1), "C vs A" = c(-1, 0, 1)),
                 adjust = "holm")
  s <- as.data.frame(summary(ct, type = "response", infer = c(TRUE, TRUE)))
  write.csv(s, file.path(OUT, paste0(name, "_contrasts.csv")), row.names = FALSE)
  p <- as.data.frame(summary(em, type = "response"))   # modellbasierte Wahrscheinlichkeiten je Zelle
  write.csv(p, file.path(OUT, paste0(name, "_emmeans.csv")), row.names = FALSE)
}

# H1 – Genauigkeit, eigener Kontext
own <- subset(a, condition %in% c("A", "B", "C"))
own$condition <- factor(own$condition, levels = c("A", "B", "C"))
m_h1 <- fit(correct ~ condition * model + (1 | qid), own, "H1")
report(m_h1, "20_H1")

# H2 – Fehlantworten unter nicht verweigerten Antworten, eigener Kontext (H2: C < A)
nr <- subset(own, category != "refusal")
nr$wrong <- as.integer(nr$category == "wrong")
m_h2 <- fit(wrong ~ condition * model + (1 | qid), nr, "H2")
report(m_h2, "21_H2")

# H3 – gemeinsamer 8B-Kontext; erwartet: conditionC:model4b und conditionC:model1.7b < 0
sh <- subset(a, condition == "A" | grepl("_ctx8b$", condition) | (model == "8b" & condition %in% c("B", "C")))
sh$condition <- factor(sub("_ctx8b$", "", sh$condition), levels = c("A", "B", "C"))
m_h3 <- fit(correct ~ condition * model + (1 | qid), sh, "H3")
report(m_h3, "22_H3")

writeLines(c(log_lines, "", capture.output(sessionInfo())), file.path(OUT, "20_model_fit_log.txt"))
message("Fertig. Ergebnisse in ", OUT, "/2*_*.csv, Protokoll in 20_model_fit_log.txt")
