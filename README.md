# Daily News Digest

Fetches 200–500 articles daily from NewsAPI + 20 RSS feeds, deduplicates with
semantic embeddings, ranks with a time-decay formula, and serves a clean top-10
digest per category via FastAPI.

## Stack

| Layer        | Technology                                    |
|--------------|-----------------------------------------------|
| Ingestion    | `httpx` + `feedparser` + `newspaper3k`        |
| AI           | `sentence-transformers` (embeddings) + zero-shot classifier |
| Storage      | SQLite (`news.db`)                            |
| Scheduler    | APScheduler (daily 5 AM IST)                  |
| API          | FastAPI                                       |
| Frontend     | Server-rendered HTML (no JS framework)        |

---

## Quick start

### 1. Clone / copy the project

```bash
cd news_aggregator
```

### 2. Create a virtual environment

```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
```

### 3. Install dependencies

```bash
pip install -r requirements.txt
```

> **Note:** `torch` + `sentence-transformers` are large (~1 GB).  
> If you want a lightweight install without AI deduplication, install only:
> ```
> pip install fastapi uvicorn httpx feedparser newspaper3k APScheduler python-dotenv numpy
> ```

### 4. Add your NewsAPI key

```bash
cp .env.example .env
# Edit .env and paste your key from https://newsapi.org/register
```

### 5. Run the pipeline once (first-time populate)

```bash
python scheduler.py --now
```

This ingests articles, runs the AI pipeline, and saves today's top-10 to `news.db`.
Expect it to take 3–10 minutes on first run (model download + body extraction).

### 6. Start the web server

```bash
uvicorn main:app --reload --port 8000
```

Open http://localhost:8000 — you'll see the HTML digest.

---

## API

| Method | Path                  | Description                        |
|--------|-----------------------|------------------------------------|
| GET    | `/`                   | HTML digest page                   |
| GET    | `/api/today-news`     | JSON — today's top 10 per category |
| GET    | `/api/news/2025-06-10`| JSON — any past date               |
| POST   | `/api/run-now`        | Trigger pipeline (needs header)    |

**Manual trigger:**
```bash
curl -X POST http://localhost:8000/api/run-now \
     -H "X-Api-Key: local-dev-secret"
```

---

## Running the scheduler (production)

```bash
# Keeps running and fires the pipeline every day at 5:00 AM IST
python scheduler.py
```

Or use a process manager like `supervisord` / `systemd` / `pm2`.

---

## Project structure

```
news_aggregator/
├── config.py          ← all settings (API keys, feeds, thresholds)
├── database.py        ← SQLite schema + helpers
├── ingestion.py       ← NewsAPI + RSS + newspaper3k
├── processor.py       ← categorise, embed, dedup, score, rank
├── scheduler.py       ← APScheduler daily job
├── main.py            ← FastAPI app + HTML frontend
├── requirements.txt
├── .env.example
└── README.md
```

---

## Tuning

| Parameter              | Location    | Effect                                      |
|------------------------|-------------|---------------------------------------------|
| `TOP_N`                | `config.py` | Articles per category (default 10)          |
| `SIMILARITY_THRESHOLD` | `config.py` | Dedup sensitivity (default 0.85)            |
| `TIME_DECAY_GAMMA`     | `config.py` | How fast old news drops (default 1.5)       |
| `SOURCE_REPUTATION`    | `config.py` | Per-source trust scores                     |
| `RSS_FEEDS`            | `config.py` | Add/remove RSS sources per category         |
| `NEWSAPI_QUERIES`      | `config.py` | Tweak search queries per category           |
| `RUN_HOUR / RUN_MINUTE`| `config.py` | Change daily run time                       |

---

## Categories

`national` · `international` · `business` · `entertainment` · `sports` · `lifestyle` · `health`
