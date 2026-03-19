# Ressist — Resume Assist

Ressist is a system that takes a **job posting** as input and uses your **already stored experience** to generate a **resume** and/or **cover letter** for that job. You choose: resume only, cover letter only, or both.

- **Experience** is stored in a local Weaviate database. You can add and view/modify entries: job experience, projects, competitions, certificates, education, and other items.
- **Search** uses a **70% vector similarity / 30% BM25** hybrid to pick the most relevant experience for each job.
- **Cover letter** is built from top-k relevant experience and, optionally, your past cover letter samples (for tone).
- **Resume** is built by an RLM that explores your full profile and can pull job-relevant experience via the same hybrid search.

---

## Prerequisites

Before you start, have the following installed and running:

| What | Purpose |
|------|--------|
| **Docker** | Runs Weaviate (vector database) locally |
| **Python 3.10+** | Backend API |
| **Node.js 18+** (and npm) | Frontend (optional; you can call the API from elsewhere) |
| **OpenAI API key** | Embeddings and text generation (or Cohere for embeddings) |
| **Deno** (optional) | Required only for **resume** generation (RLM sandbox). [Install](https://deno.land/) with: `curl -fsSL https://deno.land/install.sh \| sh` |

---

## Setup and startup (step-by-step)

### Step 1: Clone or open the project

```bash
cd /path/to/ressist
```

(Replace with your actual project path.)

### Step 2: Start Weaviate (vector database)

From the **project root** (`ressist/`):

```bash
docker compose up -d
```

Wait a few seconds, then check that the container is running:

```bash
docker compose ps
```

You should see a container named `ressist-weaviate-1` (or similar) with status “Up”. Weaviate will listen on **port 8080** (and 50051 for gRPC).

### Step 3: Configure environment variables

1. In the **project root**, copy the example env file:

   ```bash
   cp .env.example .env
   ```

2. Open `.env` and set at least:

   - **`OPENAI_API_KEY`** — Your OpenAI API key (used for embeddings and for generating resume/cover letter text).
   - **`EMBEDDING_PROVIDER`** — Set to `openai` (default) or `cohere`.
   - If you use Cohere for embeddings, set **`COHERE_API_KEY`** and `EMBEDDING_PROVIDER=cohere`.

3. Optional:
   - **`WEAVIATE_URL`** — Default is `http://localhost:8080`. Change only if Weaviate runs elsewhere.
   - **`OPENAI_MODEL`** — Model for generation (default `gpt-4o`).

Save the file.

### Step 4: Start the backend

From the **project root**:

```bash
cd backend
python -m venv .venv
source .venv/bin/activate   # On Windows: .venv\Scripts\activate
pip install -e .
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

Leave this terminal open. You should see something like:

```text
Uvicorn running on http://0.0.0.0:8000
```

The API will be at **http://localhost:8000**. You can check: open **http://localhost:8000/health** in a browser; it should return `{"status":"ok"}`.

### Step 5: Start the frontend (dashboard)

Open a **new terminal**, go to the project root, then:

```bash
cd frontend
npm install
npm run dev
```

Leave this running. The app will be at **http://localhost:5173**. The dev server proxies `/api` to the backend (port 8000), so the dashboard talks to your local API.

### Step 6: Use the app

1. Open **http://localhost:5173** in your browser.
2. **Add experience** — In “Add experience”, choose a type (Job experience, Project, Competition, Certificate, Education, Other), fill in title, company/institution, dates, and content. Click “Add experience”.
3. **View / modify experience** — In “View / modify experience”, click “Refresh list” to see everything in the database. You can **Edit** (loads into the form so you can save as new) or **Delete**.
4. (Optional) **Cover letter sample** — Paste a past cover letter so new letters match your tone.
5. **Generate** — Paste a job posting in “Generate from job posting”. Check **Generate resume** and/or **Generate cover letter**, then click **Generate**. Results appear below.

If you request a **resume** and have not installed **Deno**, the resume step will error; install Deno (see Prerequisites) and try again.

---

## Summary: what runs where

| Component | Command | URL |
|-----------|--------|-----|
| Weaviate | `docker compose up -d` (from project root) | http://localhost:8080 |
| Backend | `uvicorn app.main:app --reload ...` (from `backend/`) | http://localhost:8000 |
| Frontend | `npm run dev` (from `frontend/`) | http://localhost:5173 |

Start **Weaviate first**, then the **backend**, then the **frontend**.

---

## Experience types in the database

Each experience entry has a **type** so the system (and you) can tell them apart:

- **Job experience** — Past or current roles.
- **Project** — Side projects, open source, internal projects.
- **Competition** — Hackathons, contests, challenges.
- **Certificate** — Certifications, courses, badges.
- **Education** — Degrees, institutions, years.
- **Other** — Anything else (e.g. volunteering, speaking).

All types are stored in the same Weaviate collection and used together for hybrid search and for the resume RLM.

---

## Hybrid search: 70% vector, 30% BM25

Relevance for a job posting is computed with **hybrid search**:

- **70%** from **vector similarity** (semantic match to the job description).
- **30%** from **BM25** (keyword match).

So both meaning and exact terms (e.g. “Python”, “AWS”) influence which experiences are used for the cover letter and for the RLM when building the resume.

---

## Project layout

- **`backend/`** — FastAPI app, Weaviate client, embeddings, cover letter and resume (RLM) services.
- **`frontend/`** — React dashboard: add/view experience, paste job posting, choose resume/cover letter, generate.
- **`docker-compose.yml`** — Weaviate (and optionally other services).
- **`.env.example`** — Template for `.env` (copy to `.env` and fill in keys).

---

## Troubleshooting

- **“Connection refused” to Weaviate** — Start Weaviate first: `docker compose up -d` from project root. Check `docker compose ps`.
- **Frontend can’t reach API** — Ensure the backend is running on port 8000 and the frontend proxy targets it (default in `frontend/vite.config.js`: `target: 'http://localhost:8000'`).
- **Resume generation fails** — Install Deno and ensure it’s on your `PATH` (`deno --version`).
- **No experiences in list** — Add at least one entry in “Add experience”, then click “Refresh list” in “View / modify experience”.
