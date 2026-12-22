# AgroPulse AI

**Offline AI-powered poultry disease decision support and Smart Farm Operations platform for African farmers.**

Built for the **Africa Deep Tech Challenge 2026 — Laptop LLM track**.

## What It Is

AgroPulse AI is an offline-first platform designed to help poultry farmers, agricultural extension officers, and veterinary field workers make better day-to-day decisions. It combines poultry disease decision support with practical farm management tools so that important information can still be accessed when internet connectivity is limited or unavailable.

The system runs its AI components locally on the user's laptop. Farm records are stored locally, veterinary knowledge is retrieved locally, and the application does not depend on cloud APIs during normal operation.

## The Problem

Many poultry farmers in Nigeria and across sub-Saharan Africa have limited access to timely veterinary support. When disease symptoms appear, delays in identifying possible problems or taking appropriate action can lead to serious flock losses.

At the same time, many farming areas have unreliable internet connectivity. This makes cloud-dependent AI applications difficult to use consistently. AgroPulse AI was built around this constraint: the core system should remain useful even without an internet connection.

## The Solution

AgroPulse AI provides a local disease decision-support pipeline together with farm management and operational intelligence.

The platform can:

- Perform rule-based symptom triage against a poultry disease knowledge base compiled for this project
- Retrieve relevant veterinary information using a local RAG pipeline
- Generate structured advisory responses using a local Phi-3 Mini model
- Track livestock, mortality, feed, medication, vaccination, and egg production
- Calculate farm performance and risk indicators
- Provide smart recommendations for daily farm operations
- Detect potential mortality and disease trends
- Provide offline voice input and text-to-speech
- Generate PDF consultation reports
- Back up and restore farm records
- Provide demo cases and one-click sample farm data for quick evaluation

## Key Features

### Offline AI Disease Decision Support

- Weighted symptom matching that understands natural word order, spelling variants and denied signs ("no coughing")
- Other diseases that fit the same signs, and a clear message when they cannot be told apart
- A veterinary referral whenever sudden or multiple deaths are reported
- Coverage of 12 poultry diseases
- Veterinary knowledge retrieval using ChromaDB
- Local LLM advisory responses
- Safety-oriented language that avoids claiming a confirmed diagnosis

### Farm Intelligence

- Farm Risk Score
- Biosecurity intelligence
- Outbreak detection
- Mortality trend analysis
- Disease consultation history
- Farm health timeline

### Smart Farm Operations

- Farm Performance Score
- Smart recommendations
- Feed planning
- Mortality intelligence
- Egg production intelligence
- Vaccination calendar
- Daily farm summaries
- "What Changed" tracking between visits

### Farm Management

- Livestock records
- Mortality records
- Feed inventory
- Medication records
- Vaccination records
- Egg production records

### Additional Tools

- Offline voice input using Whisper
- Offline text-to-speech
- Interactive Plotly analytics
- PDF report export
- Demo Mode
- One-click sample farm data

## Architecture

```text
Farmer input (text or voice)
            |
            v
     Triage Engine
     (rule-based)
            |
            v
   RAG Knowledge Retrieval
   (ChromaDB + embeddings)
            |
            v
      Local LLM
     (Phi-3 Mini)
            |
            v
 Structured advisory response
 + risk intelligence
 + recommendations
            |
            v
      Local SQLite
   farm and consultation data
```

The triage engine decides which possible disease is shown. The language model only explains it, so the assessment still works when the model is not available. See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## Technology Stack

| Layer | Technology |
|---|---|
| UI | Streamlit |
| LLM | Phi-3 Mini via Ollama |
| Embeddings | sentence-transformers |
| Vector store | ChromaDB |
| Database | SQLite |
| Voice input | OpenAI Whisper |
| Voice output | pyttsx3 |
| Analytics | Plotly |
| Reports | ReportLab |

### Model and ADTC Runtime Compliance

This repository involves two different language models. They are not interchangeable:

| Model | Used by | How to get it |
|---|---|---|
| **Phi-3 Mini** (`phi3:mini`) | The application (`app.py`, `main.py`), through Ollama | `ollama pull phi3:mini` |
| **SmolLM2-135M-Instruct** (GGUF, Q4_K_M) | The ADTC benchmark submission only, through llama.cpp, as declared in `metadata.json` | `bash download_model.sh` |

The application does not load the SmolLM2 file. The benchmark figures in `REPORT.md` describe SmolLM2, not the speed of the application with Phi-3 Mini.

Model weights are not committed to the repository.

## Offline-First Design

AgroPulse AI is designed to operate without internet access after the required models and dependencies have been installed.

- The LLM runs locally
- The embedding model is loaded from `models/` and never downloaded at runtime
- ChromaDB is local
- SQLite stores farm data locally
- Whisper runs locally after its model has been downloaded
- Text-to-speech runs locally
- No cloud AI API is required during normal application use

The AI parts are optional at runtime. The application tells you what is missing and keeps the rest working:

| Missing | What still works | What does not |
|---|---|---|
| Ollama or `phi3:mini` | Triage, knowledge search, farm records, analytics, history, PDF reports | The written AI advisory. Start Ollama, then choose **Try the AI advisory again** |
| Knowledge index or embedding model | Triage, AI advisory based on the triage rules, everything else | Reference passages |
| Voice packages or FFmpeg | Everything except voice | Voice input or output |

For evaluation, all external downloads should be completed before the offline inference test begins.

## Installation

### Prerequisites

- Python 3.10, 3.11 or 3.12 (3.13 is not supported by the pinned NumPy version)
- Windows, Linux, or macOS 14 or later
- [Ollama](https://ollama.com) for the AI advisory. Everything else works without it
- About 3.5 GB of free RAM for Phi-3 Mini, plus the application itself
- Several GB of disk space for PyTorch and the models
- For voice input only: FFmpeg, and on Linux the PortAudio library (`libportaudio2`)
- For voice output on Linux only: eSpeak (`espeak`)

### Setup

Clone the repository:

```bash
git clone https://github.com/PurposeOluwadahunsi/agropulse-ai-adtc-2026.git
cd agropulse-ai-adtc-2026
```

Create and activate a virtual environment:

```bash
python -m venv venv
```

On Windows:

```powershell
venv\Scripts\activate
```

On macOS/Linux:

```bash
source venv/bin/activate
```

Install dependencies:

```bash
pip install -r requirements.txt -c constraints.txt
```

`constraints.txt` holds the tested version of every indirect package, so a future release of one of them cannot break the installation.

### Download the Models

Do this once, while online:

```bash
# Language model used by the application
ollama pull phi3:mini

# Embedding model used for knowledge retrieval
python scripts/download_embedding_model.py

# Optional: speech recognition model for voice input
python -c "import whisper; whisper.load_model('base', download_root='models')"
```

Only ADTC evaluators need the benchmark model: `bash download_model.sh`.

### Build the Knowledge Base

```bash
python knowledge/ingest.py
```

This rebuilds the search index in `vectorstore/`. It does not touch your farm records. PDF files placed in `knowledge/docs/` are included as well.

### Configuration

No configuration file or API key is needed. Two optional environment variables exist:

| Variable | Default | Purpose |
|---|---|---|
| `WHISPER_MODEL` | `base` | Whisper model size. Download the same size first |
| `AGROPULSE_LLM_TIMEOUT` | `600` | Seconds to wait for the language model before giving up. Raise it on a very slow computer |

### Check the Installation

```bash
python scripts/check_real_models.py
```

This runs the knowledge search and two consultations with the real models, on a temporary database. Add `--microphone` to test voice input and output as well.

## Running the Application

```bash
python -m streamlit run app.py
```

Then open:

```text
http://localhost:8501
```

Start Ollama first (`ollama serve`, or the Ollama desktop app) to get AI advisories. If you start it later, choose **Check AI again** in the sidebar.

There is also a terminal version: `python main.py`, or `python main.py --demo` for three preset queries.

## Troubleshooting

| Message or problem | What to do |
|---|---|
| `Ollama is not running` | Start the Ollama app or run `ollama serve`, then choose **Check AI again** |
| `phi3:mini is not installed` | Run `ollama pull phi3:mini` |
| `The knowledge index has not been built` or `could not be opened` | Run `python knowledge/ingest.py`. Farm records are not affected |
| `Local embedding model was not found` | Run `python scripts/download_embedding_model.py` while online |
| `The local AI model stopped before finishing` | It ran out of memory or time. Close other programs, restart Ollama, then choose **Try the AI advisory again** |
| `The farm database could not be opened` | Check free disk space, and close other programs using `agropulse.db`. If the file is damaged, restore a backup |
| `FFmpeg is not installed` | Install FFmpeg and restart the terminal (voice input only) |
| `The speech model has not been downloaded` | Run the Whisper command under [Download the Models](#download-the-models) |
| `The PortAudio library is missing` | On Ubuntu or Debian: `sudo apt install libportaudio2` |
| NumPy fails to install | Use Python 3.10, 3.11 or 3.12 |

## Your Data

Farm records and consultations are stored in one file, `agropulse.db`, in the project folder. Nothing is sent anywhere. The file is not encrypted, so anyone who can use your computer account can read it.

### Backup and Restore

Use **About > Create Backup**, or:

```bash
python scripts/backup_database.py create
python scripts/backup_database.py list
python scripts/backup_database.py restore backups/<file name>
```

Backups can be made while the application is running, and never replace each other. Keep a copy on another device. Close the application before a restore. The restore checks the backup, saves your current records first, and asks for confirmation.

Copying `agropulse.db` by hand can miss recent changes, because SQLite keeps them in a second file.

### Security and Privacy

The application has **no login**. Anyone who can open its address can read, change and delete the farm records. By default Streamlit also accepts connections from other devices on the same network. On a shared network, limit it to your own computer:

```bash
python -m streamlit run app.py --server.address localhost
```

Do not publish the application on the internet, for example through a tunnel, without putting access control in front of it.

## Demo Mode

AgroPulse AI includes a Demo Mode containing pre-written poultry disease scenarios. These allow a user or evaluator to explore the disease-support pipeline without manually entering a case.

The scenarios are written around:

- Newcastle Disease
- Gumboro Disease
- Coccidiosis
- Fowl Cholera
- Chronic Respiratory Disease
- Egg Drop Syndrome

The triage engine reports the intended condition for all six. The scenarios were written to describe these conditions, so this shows that the text is read as intended. It does not show diagnostic accuracy.

## Sample Farm Data

When the database is empty, the application provides a **Load Sample Farm Data** option.

This loads invented sample records for:

- Livestock
- Mortality
- Feed
- Vaccination
- Egg production

This allows the farm-management and Smart Operations features to be demonstrated quickly.

## Running Fully Offline

After all required models and dependencies have been downloaded and prepared:

1. Disconnect the laptop from the internet.
2. Make sure the local model runtime is available.
3. Launch the application:

```bash
python -m streamlit run app.py
```

4. Test disease decision support, farm management, analytics, voice features, and report generation without an internet connection.

## Responsible AI

AgroPulse AI is a **decision-support tool**, not a replacement for a veterinarian or laboratory diagnosis.

The system uses language such as "possible", "likely", and "consistent with" rather than presenting its output as a confirmed diagnosis. Veterinary professionals should be consulted before treatment decisions are made, especially for serious or potentially contagious diseases.

- **Match strength is not accuracy.** "Strong", "Moderate" and "Weak" describe how well the reported signs fit the rules. They are not probabilities and have not been calibrated against confirmed cases.
- **No clinical validation has been carried out.** The knowledge base cites FAO, OIE, NVRI and Merck, but no veterinarian has independently reviewed its entries, the scoring or the test cases.
- **AI text is unchecked.** The advisory is written by a small local model and can be wrong or incomplete.
- **The AI never gives medicine doses.** In testing, Phi-3 Mini miscopied a dose, so amounts are removed from what it reads and writes. Ask a veterinarian for the dose.
- When signs fit several diseases, the application says so and refers to a veterinarian.

## Known Limitations

- Response time can be significant on CPU-only laptops with limited RAM.
- The current veterinary knowledge base covers 12 poultry diseases.
- Vague symptom descriptions may produce no strong match rather than forcing a prediction.
- Symptom matching follows written rules, not general language understanding. Unusual wording can be missed, and a general question that names a sign ("does a twisted neck mean Newcastle?") is read as an observation. See the [triage evaluation](docs/TRIAGE_EVALUATION.md).
- Symptom matching understands English only. Hausa and Yoruba speech is transcribed as Hausa and Yoruba text, which the rules cannot read. Whisper does not support Igbo.
- The AI advisory is limited to 384 tokens and can stop before its last section. The application says when this happens.
- Farm records do not change each other: recording deaths does not reduce the livestock count.
- Voice recognition accuracy can vary by language and recording quality.
- The system does not replace laboratory testing or an in-person veterinary examination.
- The "What Changed" comparison is session-based and resets when the application session is restarted.
- The Farm Insight panel uses fixed rules, not a language model.

## Project Structure

```text
agropulse-ai-adtc-2026/
├── app.py
├── main.py
├── assets/fonts/
├── core/
├── db/
├── farm/
├── knowledge/
├── model/
├── ui/
├── voice/
├── scripts/
├── tests/
├── docs/
├── metadata.json
├── download_model.sh
├── REPORT.md
├── requirements.txt
├── constraints.txt
├── requirements-dev.txt
├── CONTRIBUTING.md
├── README.md
├── .gitignore
└── LICENSE
```

Model weights are intentionally excluded from Git. ADTC evaluators should obtain the benchmark model through `download_model.sh`.

See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for how the parts work together.

## Testing

```bash
pip install -r requirements-dev.txt
pytest
```

The tests use a temporary database and replace the AI services, so they need neither Ollama nor any model. They do not measure the quality of the AI's answers.

| Command | What it checks |
|---|---|
| `pytest` | Triage, farm records, reports, backup, voice handling and every page |
| `python scripts/evaluate_triage.py` | How symptom descriptions are read. Writes [docs/TRIAGE_EVALUATION.md](docs/TRIAGE_EVALUATION.md) |
| `python scripts/check_real_models.py` | This computer with the real models |

GitHub Actions runs the first two on Python 3.10, 3.11 and 3.12, and on Windows. A maintainer can add the `full-check` label to a pull request to run the third as well.

## Contributing

Contributions are welcome. See [CONTRIBUTING.md](CONTRIBUTING.md).

## Africa Deep Tech Challenge 2026

AgroPulse AI was developed for the **Africa Deep Tech Challenge 2026 Laptop LLM track**, with a focus on agriculture and the practical constraints faced by farmers who may have limited connectivity and computing resources.

The project combines local AI, retrieval-augmented generation, veterinary knowledge, and farm-management intelligence into one offline-first platform.

## License

This project is released under the **GNU General Public License v3.0**. The bundled DejaVu Sans font has [its own free licence](assets/fonts/LICENSE_DEJAVU).
