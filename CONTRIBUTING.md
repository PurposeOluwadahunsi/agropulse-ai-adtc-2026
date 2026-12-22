# Contributing to AgroPulse AI

Thank you for helping. Bug reports, tests, documentation and corrections to the veterinary content are all useful.

## Setting up

You do not need Ollama or any AI model to work on most of the code:

```bash
python -m venv venv
source venv/bin/activate        # Windows: venv\Scripts\activate
pip install streamlit==1.35.0 numpy==1.26.4 pandas==2.2.2 plotly==5.22.0 reportlab==4.2.0
pip install -r requirements-dev.txt
pytest
```

To run the full application, follow the installation steps in the [README](README.md).

## Before you open a pull request

1. Create a branch from `main`.
2. Keep the change small and focused on one problem.
3. For a bug fix, add a test that fails without the fix.
4. Run `pytest` and `ruff check --select E9,F63,F7,F82 .`
5. Say what you tested, and what you could not test.

## Project rules

- **Offline first.** Nothing may need the internet at runtime. Downloads belong in a separate setup step.
- **Protect farm data.** Never drop, reset or rewrite `agropulse.db`. Discuss database schema changes in an issue first.
- **Cautious language.** The app describes possible conditions. It never states a confirmed diagnosis.
- **Escape stored or generated text.** Use `html.escape` before placing it in `st.markdown(..., unsafe_allow_html=True)`.
- **Never commit** databases, model files, recordings or secrets.

## Changing veterinary content

Changes to `knowledge/vetdb.json` or to the scoring in `core/triage.py` affect the advice farmers receive. Please name a published source, add a test case to `tests/test_triage.py`, and say whether a veterinarian has reviewed the change.

## Module self-checks

Some modules have a quick manual check, such as `python -m core.triage`. Be careful with `python -m core.logbook`: it writes two sample consultations to your real `agropulse.db`.

## Licence

Contributions are accepted under the project's [GNU GPL v3.0](LICENSE) licence.
