# Architecture

## Entry points

| File | Purpose |
|---|---|
| `app.py` | Streamlit application: startup, page routing and the consultation pipeline |
| `main.py` | Terminal version of the consultation pipeline |
| `knowledge/ingest.py` | One-time build of the search index |
| `scripts/download_embedding_model.py` | One-time download of the embedding model |

## Modules

| Folder | Responsibility |
|---|---|
| `core/` | Triage, embedding, retrieval, language model, logbook, outbreak and biosecurity scoring |
| `farm/` | Farm record storage, scoring, recommendations and their pages |
| `ui/` | Styles, navigation, charts, components, PDF export and session state |
| `voice/` | Speech input (Whisper) and speech output (pyttsx3) |
| `db/` | SQLite schema and connection |
| `knowledge/` | `vetdb.json`, the veterinary knowledge base |

## Startup

`app.py` calls `run_startup()` in `ui/pipeline.py`. It opens the ChromaDB index, checks that Ollama has `phi3:mini`, warms the model up and creates a session row. If a check fails, the application stops with a message.

## A consultation

1. **Triage** (`core/triage.py`) scores each disease in `vetdb.json`: symptom phrases found in the text, extra weight for distinguishing symptoms, then aliases and keywords. A score below 4 means no match. This step decides the disease, severity and vet referral shown on screen.
2. **Retrieval** (`core/rag.py`) embeds the text with all-MiniLM-L6-v2 and fetches the closest passages from ChromaDB.
3. **Generation** (`core/llm.py`) sends the triage result, the passages and the question to Phi-3 Mini through Ollama on `localhost:11434`. `generate()` runs triage and retrieval again itself to build its prompt.
4. **Storage** (`core/logbook.py`) saves the consultation to SQLite.

If step 2 or 3 fails, the rule-based result from step 1 is still shown and saved, with a warning.

## What is not AI

The farm scores, recommendations, daily summary, "AI Insight" panel and outbreak detection are fixed rules over stored records. Farm alerts are placed above the model's answer and are not sent to the model.

## Data

`agropulse.db` holds `sessions`, `farm_log`, `livestock`, `mortality`, `feed_inventory`, `medication`, `vaccination` and `egg_production`. `db/schema.sql` runs at every startup and only creates what is missing. There is no mechanism for changing existing tables.

Vaccinations have the status `pending`, `missed` (past due, not yet done) or `completed`.

## Network use

| Component | At runtime |
|---|---|
| Triage, farm records, reports, charts | None |
| Embeddings, ChromaDB | None, once the model and index exist |
| Phi-3 Mini | `localhost` only |
| Whisper | None if the model file is in `models/`; otherwise Whisper tries to download it |
| Streamlit | Usage statistics are disabled in `.streamlit/config.toml` |
