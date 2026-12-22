# Contributing to AgroPulse AI

Thank you for helping. Bug reports, tests, documentation and corrections to the veterinary content are all useful.

## Setting up

You do not need Ollama or any AI model to work on most of the code:

```bash
python -m venv venv
source venv/bin/activate        # Windows: venv\Scripts\activate
pip install streamlit numpy pandas plotly reportlab pypdf scipy -c constraints.txt
pip install -r requirements-dev.txt
pytest
```

To run the full application, follow the installation steps in the [README](README.md).

## Before you open a pull request

1. Create a branch from `main`.
2. Keep the change small and focused on one problem.
3. For a bug fix, add a test that fails without the fix.
4. Run `pytest` and `ruff check .`
5. Say what you tested, and what you could not test.

GitHub Actions repeats these checks on Python 3.10, 3.11 and 3.12, and on Windows. If your change affects the models, retrieval or voice, run `python scripts/check_real_models.py`, or ask a maintainer to add the `full-check` label.

## Reporting bugs and suggesting improvements

Open an issue. For a bug, include what you did, what you expected, what happened, your operating system and Python version. For a triage problem, include the exact text you typed. Never attach `agropulse.db` or a backup, because it contains farm records.

For a larger change, open an issue before writing code.

## Coding conventions

- Match the style of the file you are editing. Do not reformat unrelated lines.
- Use type annotations on new functions.
- Comments explain why, not what.
- Import heavy AI packages inside the function that needs them, so that farm pages stay fast.
- Show users a message they can act on. Put technical details in the log.

## Project rules

- **Offline first.** Nothing may need the internet at runtime. Downloads belong in a separate setup step.
- **Protect farm data.** Never drop, reset or rewrite `agropulse.db`. Discuss database schema changes in an issue first.
- **Cautious language.** The app describes possible conditions. It never states a confirmed diagnosis.
- **Escape stored or generated text.** Use `html.escape` before placing it in `st.markdown(..., unsafe_allow_html=True)`.
- **Never commit** databases, model files, recordings or secrets.

## Changing veterinary content

Changes to `knowledge/vetdb.json` or to the scoring in `core/triage.py` affect the advice farmers receive. Do not change a weight only to make a case pass. If a case cannot be decided from `vetdb.json`, record it as a known gap. Please name a published source, add a case to `tests/triage_cases.py`, run `python scripts/evaluate_triage.py`, and say whether a veterinarian has reviewed the change.

## Module self-checks

Some modules have a quick manual check, such as `python -m core.triage`. Be careful with `python -m core.logbook`: it writes two sample consultations to your real `agropulse.db`.

## Licence

Contributions are accepted under the project's [GNU GPL v3.0](LICENSE) licence.
