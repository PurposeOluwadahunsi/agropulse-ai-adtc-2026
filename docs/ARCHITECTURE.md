# Architecture

## Entry points

| File | Purpose |
|---|---|
| `app.py` | Streamlit application: startup, page routing and the consultation pipeline |
| `main.py` | Terminal version of the consultation pipeline |
| `knowledge/ingest.py` | One-time build of the search index |
| `scripts/download_embedding_model.py` | One-time download of the embedding model |
| `scripts/backup_database.py` | Back up and restore farm records |
| `scripts/evaluate_triage.py` | Run the triage cases and write their report |
| `scripts/check_real_models.py` | Check a computer with the real models |

## Modules

| Folder | Responsibility |
|---|---|
| `core/` | Triage, embedding, retrieval, language model, logbook, outbreak and biosecurity scoring |
| `farm/` | Farm record storage, scoring, recommendations and their pages |
| `ui/` | Styles, navigation, charts, components, PDF export and session state |
| `voice/` | Speech input (Whisper) and speech output (pyttsx3) |
| `db/` | SQLite schema, connection, backup and restore |
| `knowledge/` | `vetdb.json`, the veterinary knowledge base |

## Startup

`app.py` calls `run_startup()` in `ui/pipeline.py`, which creates a session row and checks the optional services. Only a database that cannot be opened stops the application.

`check_services()` never raises. It returns a `ServiceStatus` that says whether the knowledge index and `phi3:mini` are ready and, if not, which command fixes it. The sidebar and the AI pages show that status.

PyTorch, ChromaDB, Whisper and the Ollama client are imported when first used. Farm pages never load them.

## A consultation

`run_analysis()` in `ui/pipeline.py` is the only pipeline. `app.py` and `main.py` both call it.

1. **Triage** decides the possible disease, severity and referral.
2. **Retrieval** (`core/rag.py`) embeds the text with all-MiniLM-L6-v2 and fetches the closest passages from ChromaDB.
3. **Generation** (`core/llm.py`) sends the triage result, the passages and the farmer's text to Phi-3 Mini through Ollama on `localhost:11434`.
4. **Storage** (`core/logbook.py`) saves the consultation to SQLite.

| If this fails | Then |
|---|---|
| Retrieval | The model answers from the triage result alone, and the page says so |
| Generation: not running, not installed, timed out, empty or cut off | No advisory is shown. Unfinished text is dropped, because it could stop halfway through an instruction |
| Triage finds nothing and retrieval fails | The model is not asked, because it would have to answer from memory |
| Storage | The result is shown with a warning that it was not saved |

`retry_advisory()` repeats steps 2 and 3 and updates the saved entry. A second entry would count as a disease cluster.

Medicine doses are removed from the prompt and from the answer (`remove_doses()` in `core/llm.py`), because Phi-3 Mini miscopied one in testing. The answer is streamed in sentences so that a dose cannot slip through in pieces.

## Triage

`core/symptom_matching.py` reads the text. `core/triage.py` scores it. All medical content is in `knowledge/vetdb.json`.

**Reading**

- Fixed expressions are rewritten to the wording in `vetdb.json` ("not eating" becomes "loss of appetite").
- Words are reduced to one form ("coughed" becomes "cough").
- A phrase matches when its words appear close together in one sentence and describe the same thing. "Swollen wattles and pale comb" is not a swollen comb.
- Negation covers only the signs directly after it. It ends at "but", a comma, "and", or any unrelated word. Missing a denial costs precision, but hiding a real sign could cost a flock.

**Scoring**

- Each sign adds its weight from `vetdb.json`, plus 3 if it is a distinguishing sign. Each keyword adds 2. A disease name adds 3, and only beside a real sign.
- Below 4 there is no match. From 10 the match is Strong, from 5 Moderate. With fewer than two signs it is always Weak.
- Signs of a healthy flock ("no mortality") count only beside an abnormal sign.
- Another disease that reaches 60% of the best score makes the result *ambiguous*. It is then never Strong and always refers to a veterinarian.
- Sudden or multiple deaths always lead to a referral, even without a match.

The thresholds are design choices, not clinical findings. See [TRIAGE_EVALUATION.md](TRIAGE_EVALUATION.md).

## What is not AI

The farm scores, recommendations, daily summary, "Farm Insight" panel and outbreak detection are fixed rules over stored records. Farm alerts are placed above the model's answer and are not sent to the model.

## Data

`agropulse.db` holds `sessions`, `farm_log`, `livestock`, `mortality`, `feed_inventory`, `medication`, `vaccination` and `egg_production`. `db/schema.sql` runs at every startup and only creates what is missing. There is no mechanism for changing existing tables.

`db/backup.py` uses SQLite's backup function, which includes changes still in the WAL file. A plain file copy can miss them.

Vaccinations have the status `pending`, `missed` (past due, not yet done) or `completed`.

## Network use

| Component | At runtime |
|---|---|
| Triage, farm records, reports, charts | None |
| Embeddings, ChromaDB | None, once the model and index exist |
| Phi-3 Mini | `localhost` only |
| Whisper | None. A missing model is reported, not downloaded |
| Streamlit | Usage statistics are disabled in `.streamlit/config.toml` |

Streamlit may look up the computer's public address once at startup, to print it in the terminal. It is not needed and fails silently offline.

## Displaying text

Farm records, model output and transcripts are escaped with `html.escape` where they are placed in HTML. In PDF reports, every value passes through one function in `ui/reports.py` that escapes it. The tests put markup in every field of every table and check every page.
