# StockQL: Schema-Aware Query Routing for Kirana Shop Owners

An AIML course project. A shop owner asks a question in English, Hinglish or Kannada (Latin letters). The system decides whether to run a safe SQL query, give a general reply, or ask for clarification, then answers in plain language.

**Main result:** on 153 held-out questions, our schema-aware deferral model had lower routing error than ordinary confidence thresholding, but it **did not meet our pre-specified success criterion**, so we do not claim that it is better. See the [final report](docs/final_report.md) and [test results](docs/results_test.md).

## How it works

```text
Question -> Router (SQL / GENERAL / CLARIFY) -> Deferral model -> Query type + slots
         -> Fixed SQL template -> Validator -> Read-only database -> Plain-language answer
```

- In the website and the evaluated system, SQL comes only from seven fixed templates. No LLM writes it. (The separate terminal-only mode below is different.)
- Three independent safety layers protect the database. All 98 safety checks pass.
- Owners upload their own CSV and get a private database.
- An admin can see new shops, browse each shop's data, and search, filter and download an activity database.
- Reloading or coming back to a dashboard asks for a new login.

## "Ask Your Shop": an AI mode in progress

`src/nlq/` adds a second mode in which an LLM (Gemini) writes the SQL, with follow-up questions for unclear words, a safety guard and an offline fallback. It is **terminal-only**, is not part of the results above, and **has no benchmark results yet**.

- Copy `.env.example` to `.env` and add your own API key. Never commit `.env`.
- The question, the table descriptions and a few example product and country names are sent to Google, which may use free-tier requests to improve its products. Result rows are not sent.
- Try it: `python src/nlq/cli.py "Who was my best customer last month?"`
- It adapts ideas from "Reliable Text-to-SQL with Adaptive Abstention" (arXiv 2501.10858) with black-box signals. It does **not** reproduce that paper.

## Setup

You need Python 3.13 and Node.js. Run these from the project folder:

```powershell
python -m pip install -r requirements.txt
cd frontend
npm install
cd ..
```

The app loads the MiniLM embedding model from the local Hugging Face cache. On a new computer, download it once:

```powershell
$env:HF_HUB_OFFLINE = "0"
python -c "from sentence_transformers import SentenceTransformer; SentenceTransformer('sentence-transformers/all-MiniLM-L6-v2')"
Remove-Item Env:HF_HUB_OFFLINE
```

## Get the data

The large data files and the database are not stored on GitHub. Download [Online Retail II](https://archive.ics.uci.edu/dataset/502/online+retail+ii) from UCI, create a `dataset` folder, and save the file as `dataset/online_retail_II.xlsx`. Then build the database from the project folder:

```powershell
python src/inspect_data.py
python src/clean_data.py
python db/build_db.py
```

A rebuilt `db/kirana.db` holds the same data, but its file fingerprint may differ from the one in `docs/frozen_config.json`.

## Run the app

Start the backend in one terminal:

```powershell
python -m uvicorn api:app --app-dir src --port 8765
```

Start the website in a second terminal:

```powershell
cd frontend
npm run dev
```

Open http://localhost:5175/setup on the computer running the app and create the admin account. This page works once, then locks. After that, admins use http://localhost:5175/admin/login and shop owners use http://localhost:5175/login. To try the owner view, sign up and upload `data/sample/sample_kirana_sales.csv`, which is **made-up demo data**.

The presentation walkthrough is in [docs/demo_script.md](docs/demo_script.md).

## Check and reproduce

```powershell
python -m unittest discover -s tests     # all tests
python src/final_report.py               # rebuilds the test tables from saved predictions
python src/make_demo_script.py           # re-checks the 10 demo questions
```

`src/final_test.py` has already run and **refuses to run again**, because the test split is used only once.

## Project map

| Path | Contents |
|---|---|
| `src/pipeline.py` | The full question-to-result pipeline |
| `src/deferral.py` | The schema-aware deferral model |
| `src/sql_validator.py`, `src/query_templates.py` | Safe SQL |
| `src/api.py`, `src/owner_assistant.py` | Web backend |
| `frontend/` | React and Vite website |
| `data/questions.csv`, `data/splits/` | Labelled questions and family-based splits |
| `docs/final_report.md` | Final report |
| `docs/freeze.md`, `docs/results_test.md` | Frozen system and final results |
| `docs/decisions.md`, `docs/progress_log.md` | Every decision and daily report |

## Before sharing this folder

Leave out `data/app/`, which holds private accounts and uploaded shop data, and `frontend/node_modules/`, which `npm install` recreates. The included `.gitignore` already keeps both out of Git.

## Limitations

- Online Retail II is a UK wholesale gift retailer, used as a **kirana-style** dataset. It is not real kirana data.
- All questions and labels came from one AI author. There was no second annotator or native-speaker review.
- The models have not been evaluated on other shops' data, including uploaded CSVs.
- Only seven query types are supported. Stock, profit and supplier questions cannot be answered.
- This is a localhost demo and is not ready for public hosting.
