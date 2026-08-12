# Multi-Agent Research Crew

A stateful multi-agent research system built with **LangGraph**, **LangChain**,
and **Google Gemini**. Given a topic, it plans a research outline, researches
each section on the live web (Tavily), and synthesizes a professional
Markdown report — wrapped in an **authenticated FastAPI backend** with
**persistent chat thread history** and a single-page **web frontend**.

## Architecture

```
                     ┌──────────┐      ┌────────────┐      ┌──────────┐
                     │ Planner  │ ───▶ │ Researcher │ ───▶ │  Writer  │ ───▶ END
                     │ (Gemini  │      │ (Gemini    │      │ (Gemini  │
                     │  1.5 Pro)│      │  1.5 Flash │      │  1.5 Pro)│
                     └──────────┘      │  + Tavily) │      └──────────┘
                                        └────────────┘
                                              ▲
                                              │ run_research(topic)
                                              │
  Browser (frontend/index.html)   FastAPI (api/app.py)   SQLite (users/threads/messages)
  ── login / register ──────────▶ /api/auth/*
  ── list / create threads ────▶ /api/threads
  ── ask a research question ──▶ /api/threads/{id}/research  ──▶ background job ──▶ graph above
  ── poll for the report ──────▶ /api/threads/{id}/messages
```

| Node       | Model            | Temp | Role                                              |
|------------|------------------|------|----------------------------------------------------|
| Planner    | gemini-3.1-pro-preview   | 0    | Breaks the topic into a 3–6 section outline        |
| Researcher | gemini-3.6-flash | 0    | Runs a Tavily search per section, summarizes hits  |
| Writer     | gemini-3.1-pro-preview   | 0    | Synthesizes all notes into a polished Markdown report |

State is carried through the graph as a `ResearchState` (Pydantic, in
`src/state.py`), covering `topic`, `outline`, `notes`, and `draft`.

### Why job-based, not a blocking HTTP request

A full crew run (multiple Gemini calls + several Tavily searches) can take
30–90+ seconds. Blocking an HTTP request that long is fragile — proxy and
browser timeouts, no progress feedback, a dropped connection wastes the
whole run. So `POST /api/threads/{id}/research` returns **immediately**
with a `pending` message, runs the graph in a background task, and the
frontend polls `GET /api/threads/{id}/messages` every few seconds until
the assistant message flips to `completed` or `failed`. See the docstring
in `api/routes/research_routes.py` for how to swap this for a real task
queue (Celery/RQ) or LangGraph Platform at higher scale.

## Project layout

```
research_crew/
├── main.py                 # CLI entry point (run the crew directly, no API/auth)
├── requirements.txt
├── .env.example
├── README.md
├── src/                     # the agent crew itself
│   ├── config.py             # env loading, LangSmith setup, Gemini model factories
│   ├── state.py               # ResearchState / GraphState schema
│   ├── tools.py                 # Tavily search tool
│   ├── agents.py                 # Planner / Researcher / Writer node logic
│   └── graph.py                    # LangGraph StateGraph wiring
├── api/                     # FastAPI backend: auth + persistent chat history
│   ├── app.py                 # FastAPI app, mounts routers + serves frontend
│   ├── database.py              # SQLAlchemy engine/session (SQLite by default)
│   ├── models.py                  # User / Thread / Message ORM models
│   ├── schemas.py                   # Pydantic request/response schemas
│   ├── auth.py                        # password hashing (bcrypt) + JWT
│   ├── deps.py                          # get_current_user dependency
│   └── routes/
│       ├── auth_routes.py                # register / login
│       ├── threads_routes.py               # thread CRUD + message history
│       └── research_routes.py                # job-based research trigger
└── frontend/
    └── index.html            # single-page chat UI (no build step — plain HTML/JS)
```

## Setup

### 1. Install dependencies

```bash
python -m venv .venv
source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

### 2. Configure API keys

Copy the example env file and fill in your keys:

```bash
cp .env.example .env
```

- **`GOOGLE_API_KEY`** — required for Gemini. Create one at
  [Google AI Studio](https://aistudio.google.com/app/apikey).
- **`TAVILY_API_KEY`** — required for web search. Get one at
  [tavily.com](https://tavily.com).

### 3. (Recommended) Configure LangSmith tracing

LangSmith gives you a full trace of every node, LLM call, and tool call in
the graph — invaluable for debugging multi-agent runs.

1. Create an account and API key at [smith.langchain.com](https://smith.langchain.com).
2. In `.env`, set:

   ```
   LANGSMITH_TRACING=true
   LANGSMITH_API_KEY=ls__your_key_here
   LANGSMITH_PROJECT=gemini-multi-agent-research
   ```

`src/config.py:configure_langsmith()` validates and exports these as the
env vars LangChain's tracer reads at runtime (including the legacy
`LANGCHAIN_*` aliases for compatibility with older LangChain versions).
If `LANGSMITH_TRACING` is unset or `false`, the app runs normally with
tracing simply disabled — no code changes needed either way.

Once enabled, every run appears in the LangSmith UI under the
`gemini-multi-agent-research` project, with each Planner/Researcher/Writer
node — and every underlying Gemini/Tavily call — shown as a nested span.

### 4. Set a JWT secret (for the API)

Add one more line to `.env`:

```
JWT_SECRET_KEY=some-long-random-string
```

If you skip this, the API still runs but logs a loud warning and falls back
to an insecure development default — fine for local testing, not for
anything you expose publicly.

> **If you already ran an earlier version of this project**, delete your
> local `research_crew.db` before starting the API again. The `User` model
> changed from email-based to username-based identity, and this project
> doesn't include migrations (Alembic) — it just creates tables fresh via
> `Base.metadata.create_all()`. An old DB file with the previous schema
> will cause column errors, not a clean upgrade.

## Usage

### Option A — CLI (no auth, no history, just run the crew)

```bash
python main.py "The impact of quantum computing on modern cryptography"
```

If no topic is given, a default demo topic is used. The script:

1. Logs each node's state transitions to stdout as it runs.
2. Prints the final Markdown report to the console.
3. Saves it to `output_report.md` in the working directory.

```python
# Programmatic use
from src.graph import run_research

result = run_research("Advances in mRNA vaccine platforms")
print(result.draft)        # final Markdown report
print(result.outline)      # the planned section list
print(result.notes)        # per-section research notes + sources
```

### Option B — Full app (auth + persistent chat history + web UI)

```bash
uvicorn api.app:app --reload
```

Then open **http://localhost:8000** in a browser:

1. **Sign up** with just a username + password (email is optional — stored
   as a bcrypt hash, never in plaintext).
2. Click **"+ New notebook"**.
3. Type a topic and hit send. The card shows a spinner while the crew
   works, then renders the Markdown report inline.
4. **Rename a notebook** either from the sidebar's "⋮" menu, or by clicking
   the title (or the pencil icon) at the top of an open notebook.
5. Every notebook and message is saved to `research_crew.db` (SQLite) —
   close the tab, come back later, log in, and your history is still there.
6. Interactive API docs are auto-generated at **http://localhost:8000/docs**
   if you want to call the API directly (e.g. from another client).

**API surface:**

| Method | Path                              | Auth | Purpose                                  |
|--------|------------------------------------|:---:|-------------------------------------------|
| POST   | `/api/auth/register`               | –   | Create an account (username + password; email optional) |
| POST   | `/api/auth/login`                  | –   | Get a JWT (`OAuth2PasswordRequestForm`, keyed on username) |
| GET    | `/api/threads`                     | ✅  | List the current user's notebooks/threads |
| POST   | `/api/threads`                     | ✅  | Create a new thread                       |
| PATCH  | `/api/threads/{id}`                | ✅  | Rename a thread                           |
| DELETE | `/api/threads/{id}`                | ✅  | Delete a thread and its messages          |
| GET    | `/api/threads/{id}/messages`       | ✅  | Get a thread's full message history       |
| POST   | `/api/threads/{id}/research`       | ✅  | Kick off a research job (202, job-based)  |

Auth uses a standard `Authorization: Bearer <token>` header; the frontend
handles this automatically once you log in (token is kept in
`localStorage`).

## Logging

Every node (`planner_node`, `researcher_node`, `writer_node` in
`src/agents.py`) logs on entry and exit — topic received, outline produced,
per-section search progress, and final draft size — via a shared logger
configured in `src/config.py`. This is independent of LangSmith and works
even with tracing disabled, so you always get a readable console trail of
state transitions.

## Before deploying this anywhere public

This is built to be a solid, working starting point — not a hardened
production auth system out of the box. Before exposing it beyond your own
machine:

- **Set a real `JWT_SECRET_KEY`** (long, random, never committed) — the
  fallback dev key is intentionally insecure.
- **Restrict CORS** in `api/app.py` (`allow_origins=["*"]` is fine for
  local dev only) once the frontend is deployed on its own origin.
- **Move off SQLite** for anything with concurrent writers — set
  `DATABASE_URL` to a Postgres DSN; no other code changes needed since
  everything goes through SQLAlchemy.
- **Add rate limiting** on `/api/auth/login` and `/api/threads/{id}/research`
  to prevent brute-forcing and to stop one user from queuing unlimited
  expensive Gemini/Tavily jobs.
- **Move the background job off the request process** — `BackgroundTasks`
  runs in the same server process/threadpool, which is fine for a demo but
  means a server restart drops in-flight jobs and there's no retry/backoff.
  Swap in Celery/RQ/arq, or run the graph via LangGraph Platform, for
  anything with real traffic.
- **Add refresh tokens / shorter access-token expiry** — the current setup
  issues a single 60-minute JWT with no refresh flow (`ACCESS_TOKEN_EXPIRE_MINUTES`
  in `.env` controls this).

## Extending the graph

The current topology is intentionally linear (Planner → Researcher →
Writer) because each stage fully depends on the previous stage's output.
Natural extensions, using the same `StateGraph` in `src/graph.py`:

- **Parallel research**: fan out one `researcher` node per outline section
  using LangGraph's `Send` API, instead of the current sequential loop
  inside `researcher_node`.
- **Critique/revise loop**: add an `editor` node after `writer` that scores
  the draft and conditionally routes back to `writer` for another pass
  (via `add_conditional_edges`).
- **Human-in-the-loop approval**: insert a breakpoint after `planner` so a
  user can edit the outline before research begins (LangGraph's
  `interrupt_before`).

## Troubleshooting

- **`RuntimeError: TAVILY_API_KEY is not set`** — confirm `.env` exists and
  is being loaded (the app calls `load_dotenv()` on import in `config.py`).
- **Gemini auth errors** — verify `GOOGLE_API_KEY` is valid and has access
  to `gemini-3.1-pro-preview` / `gemini-3.6-flash` in your Google AI Studio project.
- **No traces in LangSmith** — check that `LANGSMITH_TRACING=true` and the
  API key/project are correct; `configure_langsmith()` logs a warning if
  tracing is requested but misconfigured.
