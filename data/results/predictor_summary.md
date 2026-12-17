## Failure predictor (Objective 3, Step 7)

Each of the 1734 repair attempts (3 models x 578 elements; 0 accepted attempts without a label left out) is labelled **works** (accepted by axe-core AND passed every extra check in Step 6) or **fails** (everything else). 55% of attempts fail. Per model: gemma2:9b 59%, llama3.1:8b 53%, qwen2.5-coder:7b 51%.

Evaluation: 5-fold cross-validation grouped by airline (28 airlines): every attempt is scored by a model that never saw its airline. Metrics are for the class 'fails' (threshold 0.5).

| feature set | model | precision | recall | F1 | ROC-AUC |
|---|---|---|---|---|---|
| A (before asking the LLM) | Logistic regression | 0.70 | 0.66 | 0.68 | 0.68 |
| A (before asking the LLM) | Random forest | 0.71 | 0.72 | 0.72 | 0.76 |
| A (before asking the LLM) | XGBoost | 0.71 | 0.71 | 0.71 | 0.76 |
| B (A + the LLM's answer) | Logistic regression | 0.80 | 0.71 | 0.75 | 0.81 |
| B (A + the LLM's answer) | Random forest | 0.78 | 0.76 | 0.77 | 0.81 |
| B (A + the LLM's answer) | XGBoost | 0.83 | 0.75 | 0.79 | 0.83 |
| B without review flags | Logistic regression | 0.75 | 0.68 | 0.71 | 0.76 |
| B without review flags | Random forest | 0.77 | 0.74 | 0.76 | 0.80 |
| B without review flags | XGBoost | 0.78 | 0.73 | 0.75 | 0.80 |
| C (only fixes axe-core accepted, set B) | Logistic regression | 0.64 | 0.79 | 0.71 | 0.83 |
| C (only fixes axe-core accepted, set B) | Random forest | 0.68 | 0.76 | 0.72 | 0.86 |
| C (only fixes axe-core accepted, set B) | XGBoost | 0.67 | 0.69 | 0.68 | 0.87 |
| - | Baseline: always 'fails' | 0.55 | 1.00 | 0.71 | 0.50 |
| - | Baseline: fail rate of the rule | 0.72 | 0.70 | 0.71 | 0.71 |

- Hidden failures (set C): among the 1037 fixes axe-core accepted, 24% fail an extra check; the best model (**XGBoost**) separates them with ROC-AUC 0.87.
- Best before asking the LLM (set A): **XGBoost**, ROC-AUC 0.76.
- Best with the LLM's answer (set B): **XGBoost**, ROC-AUC 0.83, F1 0.79.
- Review effort: if a reviewer checks the accepted fixes in order of predicted risk, they find 50% of the hidden failures after checking 14% of the fixes and 80% after 33% (random order: 50% and 80%).
- Honest caveat: sets B and C contain the Step 5 review flags (text changed, content hidden, placeholder text), which overlap with some Step 6 checks. Without those flags the best set-B model still reaches ROC-AUC 0.80 (XGBoost); set A has no overlap at all.
- Most important features (mean |SHAP|, XGBoost on set B): attributes_added (0.67), answer_length_ratio (0.50), flag_text_changed (0.49), answer_tokens (0.27), answer_unchanged (0.27), n_attributes (0.26).

Charts: `charts/predictor_roc.png`, `charts/predictor_review_curve.png`, `charts/predictor_shap.png`. Per-attempt risk scores (out-of-fold): `predictor_predictions.csv`.
