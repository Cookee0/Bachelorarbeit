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
# Variante (run_all.ps1 -Variant <name>): results/<name>/ statt results/
VARIANT <- Sys.getenv("BA_VARIANT")
BASE <- if (nzchar(VARIANT)) file.path(ROOT, "results", VARIANT) else file.path(ROOT, "results")
# Probelauf (run_all.ps1 -DryRun): dry_run.csv lesen, nach dry_run/tables schreiben
DRY  <- Sys.getenv("BA_DRY_RUN") == "1"
OUT  <- file.path(BASE, if (DRY) "dry_run/tables" else "tables")
dir.create(OUT, showWarnings = FALSE, recursive = TRUE)
log_lines <- c()
say <- function(...) { s <- paste0(...); message(s); log_lines <<- c(log_lines, s) }

d <- read.csv(file.path(BASE, if (DRY) "dry_run.csv" else "runs.csv"),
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
report <- function(m, name, adjust) if (!is.null(m)) { export(m, name); contrasts_per_model(m, name, adjust) }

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
contrasts_per_model <- function(m, name, adjust) {
  # Bedingungskontraste je Modell (H1a: B/A, H1b: C/B; zusätzlich C/A).
  # p-Werte: Holm über die drei Kontraste eines Modells (H1, H2); H3 explorativ ohne Korrektur.
  # Konfidenzintervalle: unadjustiert (95 %).
  L  <- list("B vs A" = c(-1, 1, 0), "C vs B" = c(0, -1, 1), "C vs A" = c(-1, 0, 1))
  em <- emmeans(m, ~ condition | model)
  ct <- contrast(em, method = L)
  # Odds Ratios mit KI, p-Wert (Logit-Skala) je nach adjust
  s <- as.data.frame(confint(ct, type = "response", adjust = "none"))
  s$p.value <- as.data.frame(test(ct, adjust = adjust))$p.value
  s$p.adjust <- adjust
  write.csv(s, file.path(OUT, paste0(name, "_contrasts.csv")), row.names = FALSE)
  # Dieselben Kontraste als Differenz in Prozentpunkten, populationsgemittelt (siehe marginal_cells)
  mc <- marginal_cells(m)
  rows <- do.call(rbind, lapply(levels(mc$grid$model), function(k) {
    W <- t(sapply(L, function(w) drop(cell(mc, c("A", "B", "C"), k) %*% w)))
    pp_table(mc, W, names(L), k)
  }))
  write.csv(rows, file.path(OUT, paste0(name, "_contrasts_pp.csv")), row.names = FALSE)
  write.csv(pp_table(mc, diag(nrow(mc$grid)), paste(mc$grid$condition), mc$grid$model),
            file.path(OUT, paste0(name, "_marginal_probs.csv")), row.names = FALSE)
  # Wahrscheinlichkeiten je Zelle bedingt auf Random Intercept = 0 (typische Frage, nicht Mittelwert)
  p <- as.data.frame(summary(em, type = "response"))
  write.csv(p, file.path(OUT, paste0(name, "_emmeans.csv")), row.names = FALSE)
}

# Über die Stichprobe der Fragen gemittelte Zellwahrscheinlichkeiten:
# P = mean_q plogis(eta + u_q), u_q = geschätzter Random Intercept (BLUP) je Frage.
# regrid() würde bei u = 0 auswerten (typische Frage); bei großer Random-Intercept-SD liegt das
# weit unter der mittleren Genauigkeit. Das Integral über N(0, sd) passt hier ebenfalls nicht,
# weil die Frageneffekte stark nicht-normal sind (viele Fragen nie korrekt) – es überschätzt die
# Genauigkeit deutlich. Der Mittelwert über die Fragen entspricht der Zielgröße des früheren
# Frage-Bootstraps. SE per Delta-Methode über die festen Effekte (BLUPs als fest behandelt).
marginal_cells <- function(m) {
  em  <- emmeans(m, ~ condition * model)
  X   <- em@linfct
  eta <- drop(X %*% em@bhat)
  u   <- ranef(m)$qid[[1]]
  p <- vapply(eta, function(e) mean(plogis(e + u)), 0)
  J <- vapply(eta, function(e) mean(dlogis(e + u)), 0) * X   # dP/dbeta je Zelle
  list(grid = em@grid[c("condition", "model")], p = p, V = J %*% em@V %*% t(J))
}
# Gewichtsvektor über die Zellen, über Namen statt Position (robust gegen Zellreihenfolge)
cell <- function(mc, cond, mod) {
  sapply(cond, function(cn) as.numeric(mc$grid$condition == cn & mc$grid$model == mod))
}
pp_table <- function(mc, W, contrast, model = NA) {
  est <- drop(W %*% mc$p)
  se  <- sqrt(diag(W %*% mc$V %*% t(W)))
  z   <- qnorm(0.975)
  data.frame(contrast = contrast, model = model, estimate = 100 * est, SE = 100 * se,
             asymp.LCL = 100 * (est - z * se), asymp.UCL = 100 * (est + z * se))
}
gain_differences <- function(m, name) {
  # H3: Unterschied im A->C-Gewinn (pp, populationsgemittelt) zwischen 4B bzw. 1.7B und 8B;
  # ersetzt die Bootstrap-Intervalle.
  mc <- marginal_cells(m)
  gain <- function(k) drop(cell(mc, c("A", "C"), k) %*% c(-1, 1))
  W <- rbind(gain("4b") - gain("8b"), gain("1.7b") - gain("8b"))
  g <- pp_table(mc, W, c("Gewinn 4b - 8b", "Gewinn 1.7b - 8b"))
  g$model <- NULL
  write.csv(g, file.path(OUT, paste0(name, "_gain_differences_pp.csv")), row.names = FALSE)
}

# H1 – Genauigkeit, eigener Kontext
own <- subset(a, condition %in% c("A", "B", "C"))
own$condition <- factor(own$condition, levels = c("A", "B", "C"))
m_h1 <- fit(correct ~ condition * model + (1 | qid), own, "H1")
report(m_h1, "20_H1", "holm")

# H2 – Fehlantworten unter nicht verweigerten Antworten, eigener Kontext (H2: C < A)
nr <- subset(own, category != "refusal")
nr$wrong <- as.integer(nr$category == "wrong")
m_h2 <- fit(wrong ~ condition * model + (1 | qid), nr, "H2")
report(m_h2, "21_H2", "holm")

# H3 – gemeinsamer 8B-Kontext; erwartet: conditionC:model4b und conditionC:model1.7b < 0
sh <- subset(a, condition == "A" | grepl("_ctx8b$", condition) | (model == "8b" & condition %in% c("B", "C")))
sh$condition <- factor(sub("_ctx8b$", "", sh$condition), levels = c("A", "B", "C"))
m_h3 <- fit(correct ~ condition * model + (1 | qid), sh, "H3")
report(m_h3, "22_H3", "none")   # explorativ: keine Korrektur
if (!is.null(m_h3)) gain_differences(m_h3, "22_H3")

writeLines(c(log_lines, "", capture.output(sessionInfo())), file.path(OUT, "20_model_fit_log.txt"))
message("Fertig. Ergebnisse in ", OUT, "/2*_*.csv, Protokoll in 20_model_fit_log.txt")
