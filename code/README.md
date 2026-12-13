# Hybrid Gemini Campaign Agent

Allocates remaining campaign budget for each marketing request using deterministic dataset tools plus Gemini Pro (Google AI Studio) for retrieval planning, creative judgment, and rationale.

## Setup

```powershell
cd code
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
copy .env.example .env
# Edit .env and set GOOGLE_API_KEY from https://aistudio.google.com/apikey
```

## Run

From the repository root:

```powershell
# 37 sample cases
python code/main.py --sample

# Single case
python code/main.py --sample --case case_01

# Full 500 scored requests → repo-root output.csv
python code/main.py
```

## Evaluate

```powershell
python code/evaluation/main.py --sample
python code/evaluation/main.py
```

Reports land in `code/evaluation/evaluation.md` and `code/evaluation/usage_report.md`.

## Design

- **Tools** read SQLite/media and enforce `as_of` cutoffs.
- **Metrics** compute primary/secondary status and `meets_limit`.
- **Gemini** chooses tools and drafts the plan JSON (no hardcoded case answers).
- **Guardrails** clamp allocations to eligibility, scope caps, ad limits, and budget.

## Reproducibility

Runs are nondeterministic at the language-model layer. Metric tools are deterministic. Set `GEMINI_TEMPERATURE=0` for stabler wording; re-run if a case fails parse/guardrails.
