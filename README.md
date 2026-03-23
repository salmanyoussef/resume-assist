# Ressist — Resume Assist

**Why this exists:** This project was built to help draft **cover letters for freelance applications on Upwork** (and similar platforms), grounded in **my own past experience**—so proposals stay specific and consistent instead of generic. It grew into a small full-stack tool for storing experience, retrieving what fits each job, and generating **resumes** and/or **letters** in one place.

Ressist takes a **job title**, **job description**, and optional **organization / client context** (e.g. size or platform hints from job boards), then uses your **stored experience** to generate a **resume** and/or **cover letter**. You choose: resume only, cover letter only, or both.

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

You should see a container named `ressist-weaviate-1` (or similar) with status “Up”. Ressist Weaviate listens on **port 18080** (and **15051** for gRPC), so it can run alongside other projects that use 8080.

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
   - **`WEAVIATE_URL`** — Default is `http://localhost:18080`.
   - **`WEAVIATE_GRPC_PORT`** — Default is `15051`.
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
2. **Career profiles** — In “Career profiles”, add personas (e.g. AI engineer, cybersecurity, tutor) with an optional description. When adding or editing experiences, tag them with one or more profiles, or leave tags empty for **global** entries used in every lane.
3. **Add experience** — Use free-form extract, bulk extract, or the structured form. Optionally tag with profiles (see above).
4. **View / modify experience** — In “View / modify experience”, click “Refresh list”, then expand a row. You can **Edit** an entry in place, attach **testimonials**, or **Delete**. Use **Download JSON backup** to save *career profiles, all experiences, and testimonials* to a file (`GET /api/experience/export`). From the backend shell you can also run `python scripts/export_experiences_json.py path/to/backup.json`.
5. (Optional) **Cover letter sample** — Paste a past cover letter so new letters match your tone.
6. **Generate** — In “Generate from job posting”, optionally choose a **career profile** to scope experience; fill in **Job title** and **Job description** (at least one is required; both are recommended). Optionally expand **Organization / client information** for extra context. Check **Generate resume** and/or **Generate cover letter**, then click **Generate**. Results appear below.

If you request a **resume** and have not installed **Deno**, the resume step will error; install Deno (see Prerequisites) and try again.

---

## Summary: what runs where

| Component | Command | URL |
|-----------|--------|-----|
| Weaviate | `docker compose up -d` (from project root) | http://localhost:18080 |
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

### Other Weaviate classes (local Docker)

| Class | Purpose |
|--------|--------|
| **`CareerProfile`** | Named personas (AI engineer, cybersecurity, tutor, …) with optional description; experiences link via `profile_ids`. |
| **`Experience`** | Your profile entries (hybrid search + RLM); optional `profile_ids` tags for lane-specific generation. |
| **`Testimonial`** | Optional quotes linked to an experience (`experience_id`); listed in the dashboard; merged onto matching rows in hybrid search, cover letter generation, and RLM tool results. |
| **`CoverLetterSample`** | Optional past letters for tone. |
| **`JobPosting`** | One row per generate: job title, description, org hints, and a snapshot of the full context. Generated resumes/cover letters reference this via `job_posting_id`. |
| **`GeneratedResume`** / **`GeneratedCoverLetter`** | Saved outputs; **Delete job** in the dashboard removes the `JobPosting` and all linked generated docs. |
| **`JobPosting` API** | `GET /job-postings/tree` — grouped JSON for the UI. `DELETE /job-postings/{id}` — cascade delete. |

Older generated documents without a `job_posting_id` still appear under **Earlier saves** in the dashboard.

---

## Hybrid search: 70% vector, 30% BM25

Relevance for a job posting is computed with **hybrid search**:

- **70%** from **vector similarity** (semantic match to the job description).
- **30%** from **BM25** (keyword match).

So both meaning and exact terms (e.g. “Python”, “AWS”) influence which experiences are used for the cover letter and for the RLM when building the resume.

### Type-weighted re-ranking (certificates vs jobs)

After hybrid search, Ressist **fetches more candidates** than the final `top_k`, then **re-sorts** by  
`hybrid_score × type_weight` so short entries (e.g. **certificate**) are less likely to crowd out **job** or **project** experience when scores are similar. Defaults favor jobs/projects; tune with `RETRIEVAL_WEIGHT_*` and `RETRIEVAL_TYPE_BOOST` in `.env` (see `.env.example`).

### Performance (local dev)

The backend **reuses** one Weaviate connection and **reuses** OpenAI (or Cohere) embedding/chat clients instead of reconnecting on every request. The unified **Generate** endpoint runs **resume + cover letter in parallel** when both are requested. Hybrid search with type-boost fetches **fewer overfetched objects** than `3×k` while keeping quality (bounded ~`1.65×k + 12`, capped by `RETRIEVAL_MAX_CANDIDATES`). Set `WEAVIATE_REUSE_CONNECTION=false` only for special debugging.

### Resume RLM and retrieval breadth

The RLM’s `retrieve_top_k_experiences` tool **clamps `k`** per run between a **min** and **max** (and DSPy gets **`RLM_MAX_ITERATIONS`** / **`RLM_MAX_LLM_CALLS`**).

**`RLM_PARAMS_MODE`** (in `.env`):

| Mode | Behavior |
|------|-----------|
| **`fixed`** (default) | Use `RLM_RETRIEVAL_MIN_K`, `RLM_RETRIEVAL_MAX_K`, `RLM_MAX_ITERATIONS`, `RLM_MAX_LLM_CALLS` as you set them. |
| **`heuristic`** | Derives those four numbers from your **experience count**, **type mix** (many jobs/projects → treat as freelance-heavy), and **job text length** — **no extra API call**. Values are clamped to safe rails inside the code. |
| **`agent`** | One small **JSON** completion (model: **`RLM_PARAMS_AGENT_MODEL`**, default `gpt-4o-mini`) chooses budgets from a short summary; on error, falls back to **heuristic**. |

Enable DSPy logging (`DSPY_LOG_HISTORY` / `DSPY_LOG_RLM_TRAJECTORY`) to print the resolved line: `[rlm_params:heuristic] min_k=…`.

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
