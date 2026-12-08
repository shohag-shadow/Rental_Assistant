# Rent Assist — Conversational Rental Property Assistant

A full-stack AI assistant for finding rental homes in South Asia.
It combines a **FastAPI** backend, a **LangGraph** tool-calling agent, **PostgreSQL + pgvector**
retrieval, persistent per-user memory, and a dependency-free web UI.

Ask in natural language — *"2 bedroom flat in Dhaka under 20000"*, *"cheapest option in
Chattogram"*, *"apartment where cats are allowed"* — and the agent answers from real
listing data, never from thin air.

---

## Table of contents

- [What it does](#what-it-does)
- [Feature highlights](#feature-highlights)
- [Architecture](#architecture)
- [Tech stack](#tech-stack)
- [Quick start (local)](#quick-start-local)
- [Configuration](#configuration)
- [Database setup: init and seeding](#database-setup-init-and-seeding)
- [Running the app](#running-the-app)
- [API reference](#api-reference)
- [Agent tools](#agent-tools)
- [Data and seeding](#data-and-seeding)
- [Docker](#docker)
- [Deployment: Neon + Render](#deployment-neon--render)
- [Troubleshooting](#troubleshooting)
- [Security notes](#security-notes)
- [Design notes](#design-notes)
- [Project structure](#project-structure)
- [Known limitations and next steps](#known-limitations-and-next-steps)

---

## What it does

1. A user signs up, logs in, and gets a JWT access/refresh token pair.
2. They open a chat thread and ask for a rental in plain English.
3. A LangGraph agent decides which tools to call: SQL filtering, semantic (vector)
   search over descriptions/amenities/policies, detail lookups, or the app's own
   privacy policy and license agreement.
4. Tool results are streamed back as Markdown — tables, lists, links — in the chat UI.
5. Search criteria can be remembered across conversations, and long threads are
   automatically summarized so the assistant never loses the thread.

Everything is scoped per user: chats, checkpoints, and long-term memory are isolated
by `user_id`, and every chat route verifies thread ownership before touching state.

---

## Feature highlights

### Conversational agent (LangGraph + LangChain)

- **Tool-calling agent** built with `create_agent`, a custom state schema, and two
  middleware layers.
- **7 purpose-built tools** covering structured search, pagination, detail lookup,
  cheapest-match selection, semantic search, cross-conversation preferences, and
  policy/license Q&A.
- **Grounded answers**: the system prompt forbids inventing amenities, availability,
  or prices, and requires the model to say when information is unavailable.
- **Typed tool inputs** with Pydantic schemas (`min_length`, `ge`/`le` bounds), so bad
  arguments are rejected before they hit the database.
- **Graceful tool failures**: every tool sets `handle_tool_error`, so a missing
  property or empty result becomes a readable message instead of a 500.
- **Retry with backoff** on the message pipeline (3 attempts, exponential jitter).

### Retrieval and search

- **Structured SQL search** over the current demo listings: city (case-insensitive partial
  match), minimum bedrooms, maximum rent, optional currency and country filters.
- **Paged results** (10 per page) ordered by rent then `property_id`. Page 2+ reuses
  the criteria stored in graph state, so *"show me more"* works without repeating
  filters, and the model is told exactly how many results remain.
- **Helpful empty states**: when nothing matches, the tool returns the list of cities
  that actually have listings.
- **Semantic search with pgvector**: property descriptions, amenities, and policies are
  embedded through Gemini Embedding 001 (768 dimensions) and searched by cosine
  relevance, with hard metadata pre-filters for city, exact bedrooms, exact bathrooms,
  and max rent.
- **Chunk-level explanations**: results include the relevance score and the matched
  text chunks (details / amenities / policy) so the answer is auditable.
- **Document RAG for app policy**: the privacy policy (PDF) and license agreement
  (text) are chunked and embedded, then retrieved separately from property data.

### Memory and context management

- **Long-term preference store** (LangGraph Postgres store, namespaced per user):
  city, bedrooms, max rent, currency, and country survive across chats.
- **Merge-on-save semantics**: omitted fields keep their previous value, and blank
  strings never erase a saved preference. Saving with no arguments snapshots the last
  search's criteria.
- **Automatic prompt injection**: saved preferences are re-injected into the system
  prompt on every turn as defaults.
- **Summarize-and-trim middleware**: old turns are trimmed to a token budget and
  replaced with an LLM-written rolling summary, keeping conversations coherent past the
  context window.
- **Explicit `context_full` state**: once only one turn survives and a summary exists,
  the thread is flagged, the UI swaps the composer for a "start a new conversation"
  prompt, and the model is told older messages are gone.

### Authentication and API

- **JWT auth with refresh-token rotation**: 15-minute access tokens, 7-day refresh
  tokens, separate signing keys and a `type` claim checked on every decode.
- **Argon2 password hashing** via `pwdlib` (time cost 3, 64 MB memory, parallelism 4),
  with transparent hash upgrades on login.
- **Async SQLAlchemy 2.0** models for users, chats, and properties; async endpoints
  throughout.
- **Ownership checks** on every chat route — a thread is only visible to its owner.
- **Chat lifecycle**: create, list, load full history, rename, delete. Deleting a chat
  also deletes its LangGraph checkpoint thread.
- **History reconstruction**: because the middleware rewrites `state["messages"]` each
  turn, history is rebuilt by walking checkpoint snapshots oldest-to-newest and
  de-duplicating messages, so old turns stay visible in the UI.
- **Operational endpoints**: `/health` (liveness) and `/health/ready` (database
  readiness). OpenAPI docs at `/docs` are enabled outside production and disabled by
  default when `APP_ENV=production`.

### Frontend (no build step, no CDN)

- Single-page app served directly by FastAPI from `frontend/`.
- Sign-up / log-in tabs, automatic token refresh on `401`, and logout.
- Chat sidebar with rename, delete, and creation timestamps.
- **Markdown rendering** with a vendored `marked` build (GFM tables, lists, code).
- **XSS-safe by construction**: model output is HTML-escaped before Markdown parsing,
  links get `rel="noopener noreferrer"`, and wide tables are wrapped in scroll
  containers.
- Typing indicator, auto-growing composer, `Enter` to send / `Shift+Enter` for a new
  line, and a responsive layout that collapses on mobile.
- All requests are relative paths, so the app works unchanged behind HTTPS on a custom
  domain or a Render hostname.

### Data pipeline

- **Idempotent seeding**: validates each JSON record with Pydantic, skips invalid rows
  with a report, and upserts by `property_id` using PostgreSQL `ON CONFLICT DO UPDATE`.
- **Idempotent vector indexing**: chunks for the properties (or policy documents) being
  re-imported are deleted before new ones are written, so re-running the importer never
  duplicates embeddings.
- **Seed corpus**: demo listings in `app_data/properties.json`, plus the privacy policy
  and license agreement.

---

## Architecture

```
┌──────────────────────────────────────────────────────────────────────┐
│  Browser — vanilla JS SPA (frontend/)                                │
│  auth · chat sidebar · Markdown bubbles · token refresh              │
└───────────────────────────────┬──────────────────────────────────────┘
                                │ fetch (Bearer access token)
┌───────────────────────────────▼──────────────────────────────────────┐
│  FastAPI (main.py)                                                   │
│  /auth  /users  /chats  /health  /health/ready  + static frontend    │
└───────────────┬───────────────────────────────┬──────────────────────┘
                │                               │
┌───────────────▼──────────────┐  ┌─────────────▼──────────────────────┐
│  LangGraph agent             │  │  Async SQLAlchemy 2.0              │
│  create_agent + middleware   │  │  users · chats · rental_property   │
│  ┌────────────────────────┐  │  └─────────────┬──────────────────────┘
│  │ Summarize & trim       │  │                │
│  │ Tool-call validation   │  │  ┌─────────────▼──────────────────────┐
│  └────────────────────────┘  │  │  PostgreSQL + pgvector             │
│  7 tools · state · store     │  │  checkpoints · long-term store     │
└───────────────┬──────────────┘  │  vector collection: rental_listings│
                │                 └────────────────────────────────────┘
┌───────────────▼──────────────────────────────────────────────────────┐
│  LLM provider (OpenAI-compatible, configurable via environment)       │
└──────────────────────────────────────────────────────────────────────┘
```

**Request flow for a message**

```
POST /chats/{thread_id}/messages
  → ownership check (chats.user_id == current user)
  → agent.ainvoke(..., thread_id=chat.thread_id, context={user_id})
      → middleware: trim history, summarize removed turns,
                    load saved preferences, rebuild system prompt
      → model chooses tools → tools query SQL / pgvector
      → middleware: retry once if the provider rejects tool arguments
  → last AIMessage returned as `reply`, plus `context_full`
```

**Startup and shutdown** (`main.py` lifespan)

```
startup:  validate settings → SELECT 1 (fail fast with a readable error)
        → optional CREATE TABLE IF NOT EXISTS for app models (RUN_SCHEMA_INIT)
        → open psycopg pool → checkpointer.setup() → store.setup() → compile agent
shutdown: clear agent → close psycopg pool → dispose SQLAlchemy engine
```

---

## Tech stack

| Layer            | Technology                                                                 |
| ---------------- | -------------------------------------------------------------------------- |
| API              | FastAPI, Uvicorn, Pydantic v2, pydantic-settings                            |
| Agent            | LangGraph, LangChain (`create_agent`, middleware, tools, runtime)           |
| Persistence      | PostgreSQL 17, pgvector, async SQLAlchemy 2.0, `psycopg` 3                  |
| Agent state      | LangGraph Postgres checkpointer + Postgres long-term store                  |
| Retrieval        | `langchain-postgres` PGVector, Gemini Embedding 001 via Google API            |
| Documents        | `PyPDFLoader`, `TextLoader`, `RecursiveCharacterTextSplitter`               |
| Auth             | PyJWT, `pwdlib` with Argon2                                                 |
| Frontend         | Vanilla JS, hand-written CSS, vendored `marked` (no framework, no bundler)   |
| Infrastructure   | Docker, Docker Compose (local dev DB), Render + Neon (production)            |

Dependency versions are pinned in `requirements.txt` to the set the project is tested
with. `requirements-dev.txt` only adds the test runner.

---

## Quick start (local)

**Prerequisites:** Python 3.12, Docker with Compose.

```bash
# 1. Start PostgreSQL with pgvector
docker compose up -d

# 2. Create an environment and install dependencies
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements-dev.txt

# 3. Configure the app (see Configuration below)
cp .env.example .env
#    set MODEL / MODEL_PROVIDER / API_KEY / BASE_URL to your provider

# 4. Prepare the schema (creates tables, checkpoint/store tables, vector tables)
python -m database.init_db

# 5. Seed listings and build the vector index
python -m database.import_data

# 6. Run the app
uvicorn main:app --reload
```

Then open:

- **App:** http://127.0.0.1:8000 — sign up, then chat.
- **API docs:** http://127.0.0.1:8000/docs
- **Liveness:** http://127.0.0.1:8000/health
- **Readiness:** http://127.0.0.1:8000/health/ready

> The first import sends the listing and policy text to the Gemini API for embedding,
> so it may take a few minutes depending on API quotas. Both SQL rows and vector chunks
> are required — search tools query them, not the JSON file. No embedding model weights
> are downloaded to the app server.

---

## Configuration

Configuration comes from environment variables or `.env`, read by `settings.py` and
validated at import time. A missing `DATABASE_URL`, or a missing/short JWT secret in
production, stops the process with a clear message. `.env` is git-ignored;
`.env.example` lists every variable.

### Runtime

| Variable      | Default       | Purpose                                                        |
| ------------- | ------------- | -------------------------------------------------------------- |
| `APP_ENV`     | `development` | `development`, `production` or `test`. Production is strict.    |
| `DEBUG`       | `false`       | Enables FastAPI debug mode. Never enable in production.         |
| `LOG_LEVEL`   | `INFO`        | Root log level.                                                 |
| `ENABLE_DOCS` | env-dependent | `/docs` and `/openapi.json`. Defaults to off in production.     |

### HTTP

| Variable       | Default   | Purpose                                                          |
| -------------- | --------- | ---------------------------------------------------------------- |
| `HOST`         | `0.0.0.0` | Bind address used by the container/start command.                 |
| `PORT`         | `8000`    | Bind port. Render injects `PORT` automatically.                   |
| `CORS_ORIGINS` | *(empty)* | Comma-separated browser origins. Empty = same-origin only, which is correct when this app serves the frontend. |

### Database

| Variable                    | Default | Purpose                                                                 |
| --------------------------- | ------- | ----------------------------------------------------------------------- |
| `DATABASE_URL`              | —       | **Required.** `postgresql://` or `postgresql+psycopg://` URL.            |
| `DATABASE_PASSWORD`         | —       | Optional override for the URL password; escaped safely for special characters. |
| `DATABASE_SSLMODE`          | —       | Applied as `?sslmode=...` when the URL has none (Neon URLs already include it). |
| `DATABASE_POOL_SIZE`        | `5`     | SQLAlchemy pool connections per worker.                                  |
| `DATABASE_MAX_OVERFLOW`     | `10`    | Extra connections allowed under load.                                    |
| `DATABASE_POOL_TIMEOUT`     | `30`    | Seconds to wait for a pooled connection.                                 |
| `DATABASE_POOL_RECYCLE`     | `1800`  | Recycle connections after this many seconds (helps with idle proxies).   |
| `DATABASE_CONNECT_TIMEOUT`  | `10`    | libpq connect timeout.                                                   |
| `RUN_SCHEMA_INIT`           | `true`  | Create missing app tables at startup. Additive only; never drops or alters. |
| `LANGGRAPH_POOL_MIN_SIZE`   | `1`     | psycopg pool for the checkpointer + store.                               |
| `LANGGRAPH_POOL_MAX_SIZE`   | `10`    | Maximum connections for that pool.                                       |
| `LANGGRAPH_POOL_TIMEOUT`    | `30`    | Seconds to wait for a pooled LangGraph connection.                       |

`DATABASE_URL` notes:

- `postgres://` and `postgresql://` are normalized to `postgresql+psycopg://`.
- Other drivers (`asyncpg`, `psycopg2`) are rejected; the app uses psycopg 3 for both
  SQLAlchemy and LangGraph.
- Passwords are parsed and re-encoded through SQLAlchemy's `URL`, so `@`, `/`, `:`, `#`
  and `%` survive intact. If a URL still will not parse, put the password in
  `DATABASE_PASSWORD` and omit it from the URL.

### Authentication

| Variable                     | Default | Purpose                                              |
| ---------------------------- | ------- | ---------------------------------------------------- |
| `SECRET_KEY`                 | —       | Access-token signing key. **Required in production**, ≥ 32 chars. |
| `REFRESH_SECRET_KEY`         | —       | Refresh-token signing key. Must differ from `SECRET_KEY`. |
| `ACCESS_TOKEN_EXPIRE_MINUTES`| `15`    | Access-token lifetime.                                |
| `REFRESH_TOKEN_EXPIRE_DAYS`  | `7`     | Refresh-token lifetime.                               |

Generate secrets with:

```bash
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

In development, missing secrets fall back to fake defaults with a warning.
Production refuses to start without them.

### LLM and embeddings

| Variable                | Default                                        | Purpose                                   |
| ----------------------- | ---------------------------------------------- | ----------------------------------------- |
| `MODEL`                 | `openai/gpt-oss-20b`                           | Chat model name.                          |
| `MODEL_PROVIDER`        | `openai`                                       | LangChain provider id.                    |
| `API_KEY`               | —                                              | Provider API key.                         |
| `BASE_URL`              | —                                              | Base URL for OpenAI-compatible endpoints. |
| `MODEL_TEMPERATURE`     | `0.2`                                          | Sampling temperature.                     |
| `MODEL_TIMEOUT_SECONDS` | `10`                                           | Per-request model timeout.                |
| `GOOGLE_API_KEY`        | —                                              | Gemini API key; property/policy text is sent to Google for embedding. |
| `EMBEDDING_MODEL`       | `gemini-embedding-001`                         | Gemini embedding model (must match indexed data). |
| `EMBEDDING_DIMENSIONS`  | `768`                                          | Recommended lower output size; changing it requires rebuilding vector tables. |
| `VECTOR_COLLECTION`     | `rental_listings`                              | pgvector collection name.                 |
| `EMBEDDING_CHUNK_SIZE`  | `500`                                          | Characters per chunk.                     |
| `EMBEDDING_CHUNK_OVERLAP`| `50`                                          | Chunk overlap.                            |
| `SEED_DATA_DIR`         | `app_data`                                     | Directory with the seed files.            |

> Changing `EMBEDDING_MODEL` or `EMBEDDING_DIMENSIONS` requires rebuilding the
> vector tables and re-indexing; use the confirmation-gated command described below.

---

## Database setup: init and seeding

Schema setup and data import are separate. The web server only runs the optional
`CREATE TABLE IF NOT EXISTS` for application models, which adds missing tables and
never touches existing ones.

### 1. Initialize a fresh database

```bash
python -m database.init_db
```

It verifies the connection, enables the `vector` extension, creates the application
tables (`users`, `chats`, `rental_property`), creates LangGraph's checkpoint and store
tables, and creates the pgvector tables and the `rental_listings` collection. Every
step is additive and can be re-run. To inspect without changing anything:

```bash
python -m database.init_db --check
```

### 2. Schema changes

There are no migrations. `Base.metadata.create_all`, run by `database.init_db` and at
startup when `RUN_SCHEMA_INIT` is on, only creates tables that do not exist yet. It
never alters or drops a column, so a change to an existing model needs a manual
`ALTER TABLE` in each environment before the new code is deployed.

### 3. Import property data

```bash
python -m database.import_data
```

- Validates each record with `PropertyCreate`; invalid rows are reported and skipped.
- Upserts by `property_id` (`ON CONFLICT DO UPDATE`), so re-running refreshes rows
  instead of duplicating them.
- Re-embeds every property and replaces its existing chunks, so the vector index has
  no duplicates.
- Also embeds `privacy_policy.pdf` and `license_agreement.txt`, replacing the old
  policy/license chunks.

Useful flags:

```bash
python -m database.import_data --skip-vectors     # SQL rows only (fast, no model)
python -m database.import_data --properties-only  # skip the policy documents
python -m database.import_data --policies-only    # re-index policy documents only
```

`SEED_DATA_DIR`, `--file` and `--data-dir` override the input location. Relative paths
are resolved against the project root. The app never runs this on startup.

---

## Running the app

### Development

```bash
uvicorn main:app --reload
```

### Production (bare process)

```bash
uvicorn main:app --host 0.0.0.0 --port ${PORT:-8000} --proxy-headers --forwarded-allow-ips='*'
```

No `--reload`, binds `0.0.0.0`, honours the platform `PORT`, and trusts the reverse
proxy so redirects/URLs are generated as HTTPS. Multiple workers are possible
(`--workers 2`) once the database connection budget is checked
(`DATABASE_POOL_SIZE + DATABASE_MAX_OVERFLOW` per worker).

---

## API reference

| Method   | Path                        | Description                                          |
| -------- | --------------------------- | ---------------------------------------------------- |
| `POST`   | `/auth/signup`              | Create a user (unique username and email)            |
| `POST`   | `/auth/login`               | Exchange username + password for a token pair        |
| `POST`   | `/auth/refresh`             | Rotate a valid refresh token into a new pair         |
| `GET`    | `/users/me`                 | Current authenticated user                           |
| `GET`    | `/users/protected-data`     | Demo protected endpoint                              |
| `POST`   | `/chats/`                   | Create a chat thread (UUID `thread_id`)              |
| `GET`    | `/chats/`                   | List the current user's chats, newest first          |
| `GET`    | `/chats/{thread_id}`        | Full message history + `context_full` flag           |
| `POST`   | `/chats/{thread_id}/messages` | Send a message, get the assistant reply            |
| `PATCH`  | `/chats/{thread_id}`        | Rename a chat                                        |
| `DELETE` | `/chats/{thread_id}`        | Delete a chat and its checkpoints                    |
| `GET`    | `/health`                   | Liveness probe (no database access)                  |
| `GET`    | `/health/ready`             | Readiness probe (`SELECT 1`; `503` when unreachable)  |

All `/chats` and `/users` routes require `Authorization: Bearer <access_token>`.
Access tokens live 15 minutes; the frontend silently refreshes and retries once on
`401`.

Signup validation: username 3–50 characters of letters, digits, `.`, `_`, `-`;
password 8–128 characters; valid email; `full_name` ≤ 100 characters.

---

## Agent tools

| Tool                            | What it does                                                                 |
| ------------------------------- | ---------------------------------------------------------------------------- |
| `search_properties`             | SQL search by city, min bedrooms, max rent, optional currency/country. Paged 10 at a time, sorted by rent. Reports totals, page range, and remaining results. |
| `get_property_details`          | Full record for one `property_id`: rent, rooms, amenities, policy, coordinates, description. |
| `get_minimum_priced_property`   | Cheapest property among the current conversation's matched results.          |
| `semantic_search_properties`    | Vector search over descriptions, amenities, and policies with city/bedrooms/bathrooms/max-rent pre-filters. Returns relevance scores and matched chunks. |
| `get_search_preferences`        | Read the user's saved criteria from long-term memory.                        |
| `save_search_preferences`       | Merge new criteria into long-term memory; no-arg call saves the last search.  |
| `search_app_policy_and_license` | RAG over the privacy policy PDF and license agreement.                       |

---

## Data and seeding

```
app_data/
├── properties.json        # Demo listings (validated by PropertyCreate)
├── privacy_policy.pdf     # embedded as type="privacy"
└── license_agreement.txt  # embedded as type="license"
```

The structured columns power `search_properties`; the vectors power
`semantic_search_properties`. The app assumes both have been seeded.

---

## Docker

The image contains the API, frontend assets and seed data. It does not include
PostgreSQL; point `DATABASE_URL` at a managed database.

```bash
docker build -t rent-assist .
docker run --rm -p 8000:8000 --env-file .env rent-assist
```

Notes:

- Runs as non-root user `app` (UID 10001).
- `python:3.12-slim-bookworm`; embeddings run through Gemini's API, so no local
  transformer runtime or model cache is needed.
- `.dockerignore` keeps `.env`, `.git`, the virtualenv and tests out of the image.
- `HEALTHCHECK` hits `/health` (liveness), so a database hiccup will not restart the
  container.
- The model cache lives in `/home/app/.cache/huggingface`. Bake it in or mount a volume
  to skip the first-use download.

Local development database only (not required in production):

```bash
docker compose up -d     # pgvector/pgvector:pg17 on localhost:5432
```

---

## Deployment: Neon + Render

Target architecture: **Render** runs the FastAPI app (which also serves the frontend);
**Neon** provides PostgreSQL with pgvector.

### 1. Create the hosted PostgreSQL database (Neon)

1. Create a Neon project and database (the default `neondb` is fine).
2. In **Dashboard → Connect**, copy the connection string. It looks like:
   ```
   postgresql://USER:PASSWORD@ep-cool-name-123456.region.aws.neon.tech/neondb?sslmode=require
   ```
3. Add the psycopg driver marker so SQLAlchemy uses the async psycopg 3 dialect:
   ```
   postgresql+psycopg://USER:PASSWORD@ep-cool-name-123456.region.aws.neon.tech/neondb?sslmode=require
   ```
   (`postgresql://` is also accepted and normalized automatically.)
4. Keep the pooled connection string for the app; use the direct (non-pooled)
   string for one-off schema commands if the pooled endpoint rejects DDL.

### 2. Enable pgvector

`python -m database.init_db` runs `CREATE EXTENSION IF NOT EXISTS vector`. If you
prefer to do it manually, run once against the Neon database:

```sql
CREATE EXTENSION IF NOT EXISTS vector;
```

The Neon database owner has the required privilege. Verify with:

```sql
SELECT extname FROM pg_extension WHERE extname = 'vector';
```

### 3. Set environment variables in Render

Create a **Web Service** from your GitHub repository and configure:

| Key | Value |
| --- | ----- |
| `APP_ENV` | `production` |
| `DATABASE_URL` | `postgresql+psycopg://...neon.tech/neondb?sslmode=require` |
| `SECRET_KEY` | 48+ random characters |
| `REFRESH_SECRET_KEY` | 48+ different random characters |
| `API_KEY` | your LLM provider key |
| `GOOGLE_API_KEY` | your Gemini API key for embeddings |
| `MODEL` | e.g. `openai/gpt-oss-20b` |
| `MODEL_PROVIDER` | e.g. `openai` |
| `BASE_URL` | provider base URL (if required) |
| `PYTHON_VERSION` | `3.12.3` (or your pinned 3.12 patch) |
| `RUN_SCHEMA_INIT` | `true` (creates missing tables at startup) |

Optional: `LOG_LEVEL`, `EMBEDDING_MODEL`, `EMBEDDING_DIMENSIONS`, `DATABASE_POOL_SIZE`,
`DATABASE_MAX_OVERFLOW`, `CORS_ORIGINS` (only if you host the frontend elsewhere).

**Build command**

```bash
pip install -r requirements.txt
```

**Start command**

```bash
uvicorn main:app --host 0.0.0.0 --port $PORT --proxy-headers --forwarded-allow-ips='*'
```

Render terminates TLS and forwards `X-Forwarded-*`; `--proxy-headers` makes the app
aware it is served over HTTPS. `$PORT` is injected by Render.

**Health check path:** `/health` (liveness). Use `/health/ready` for a stricter check
that includes database connectivity.

If you prefer Docker on Render: set the environment to **Docker**, keep the included
`Dockerfile`, and set the health check path to `/health`. The `CMD` already reads
`$PORT`.

### 4. Deploy from GitHub

1. Push the repository (with `.env` untracked — see Security notes).
2. In Render, connect the repo, pick the branch, and save the service.
3. Render installs dependencies and starts the app. Watch the logs for:
   ```
   Database connection verified.
   LangGraph checkpoint and store tables ready.
   Gemini embedding client ready.
   Application startup complete.
   ```
   The embedding model runs on Gemini's API, so the app does not download or load
   transformer weights into Render's memory.
4. If startup fails, the process exits non-zero with a message naming the missing
   variable, connection problem, or embedding-client configuration failure.

### 5. Initialize the database

Run this once against the hosted database, from the Render **Shell** tab (or any
machine with the environment variables set):

```bash
python -m database.init_db --wait-seconds 60
```

It adds the vector extension, any missing application tables, the LangGraph tables and
the pgvector tables. It never drops or rewrites anything, so it is safe to re-run.

### 6. Rebuild embeddings with Gemini

For an existing database migrating from the local model, deploy the Gemini embedding
configuration, set `GOOGLE_API_KEY`, then run this once from the Render Shell. On a
brand-new database, skip this reset and seed data normally in the next step.

```bash
python -m database.rebuild_embeddings --confirm
```

The command validates the files and API first, then replaces `rental_property` with the
valid records in `app_data/properties.json`, drops the old PGVector tables, and rebuilds
vectors from the current property and policy/license data. It removes listings not in
the JSON but preserves users and chats. It refuses to clear data if the planned rebuild
needs more than 900 inputs, leaving headroom under the 1,000/day Free Tier limit.
Gemini requests are also throttled to 90 inputs per rolling minute. Run during a
maintenance window: semantic search is unavailable while vectors are rebuilding. For
the current reduced demo data, expect roughly 7 minutes after the daily quota resets.

### 7. Import property data

```bash
python -m database.import_data
```

Expected output ends with counts of properties and chunks. Re-running is safe; it
updates rows and replaces chunks rather than duplicating them. On an existing database
being migrated to Gemini, run the rebuild step above instead of importing the seed data
again.

For a fast first deploy you can write rows first and index later:

```bash
python -m database.import_data --skip-vectors   # instant, SQL only
python -m database.import_data --policies-only  # optional, policy documents
```

Note that semantic search returns nothing until the vectors are built.

### 8. Verify the health endpoint

```bash
curl https://your-service.onrender.com/health
# {"status":"ok"}

curl https://your-service.onrender.com/health/ready
# {"status":"ready","database":"ok"}
```

### 9. Verify authentication

```bash
curl -X POST https://your-service.onrender.com/auth/signup \
  -H 'Content-Type: application/json' \
  -d '{"username":"demo","email":"demo@example.com","password":"demo-pass-123"}'

curl -X POST https://your-service.onrender.com/auth/login \
  -H 'Content-Type: application/json' \
  -d '{"username":"demo","password":"demo-pass-123"}'
```

Then use the returned access token:

```bash
curl https://your-service.onrender.com/users/me -H "Authorization: Bearer $ACCESS"
```

Also confirm a refresh token is rejected as an access token (expect `401`).

### 10. Verify structured property search

Open the app, create a chat, and ask *"2 bedroom flat in Dhaka under 20000"*. The
answer should cite real `property_id`s. Equivalently, check the data directly:

```sql
SELECT count(*) FROM rental_property;
SELECT count(*) FROM rental_property
 WHERE city ILIKE '%Dhaka%' AND number_of_bedrooms >= 2 AND rent <= 20000;
```

### 11. Verify semantic property search

Ask *"apartment where cats are allowed with generator backup"* in a chat. The agent
calls `semantic_search_properties`, which requires the vector index:

```sql
SELECT count(*) FROM langchain_pg_embedding;
SELECT count(*) FROM langchain_pg_collection WHERE name = 'rental_listings';
```

If both return data and the assistant still cannot match, the embedding model was
probably changed after indexing — re-run the importer.

### 12. Verify conversation history and LangGraph persistence

1. Send two messages in a chat, reload the page: both turns must reappear
   (`GET /chats/{thread_id}` rebuilds them from checkpoints).
2. Restart the Render service, reopen the same chat: history must still be there.
3. Ask the assistant to remember a preference ("remember I want 2 bedrooms in Dhaka
   under 20000"), then start a new chat and ask for "a place like before" — the saved
   criteria should be applied.

```sql
SELECT count(*) FROM checkpoints;
SELECT count(*) FROM store;
```

## Troubleshooting

| Symptom | Cause and fix |
| --- | --- |
| Startup: `DATABASE_URL is required` | Variable missing in Render → add it and redeploy. |
| Startup: `Missing required production secrets` | `SECRET_KEY` / `REFRESH_SECRET_KEY` unset or < 32 chars. |
| Startup: `cannot connect to the PostgreSQL database` | Wrong host/port/user, or Neon suspended. Check `sslmode=require`; retry with `--wait-seconds`. |
| `password authentication failed` | Password contains special characters → set `DATABASE_PASSWORD` separately. |
| `extension "vector" is not available` | Connected to a database that is not pgvector-enabled, or the role cannot create extensions. Use Neon (pgvector preinstalled) and the owner role. |
| Semantic search returns nothing | Vectors not built → `python -m database.import_data`; confirm `langchain_pg_embedding` has rows. |
| `/health` OK but `/health/ready` 503 | Database unreachable from the service; check Neon IP/SSL settings and pool limits. |
| `prepared statement already exists` on a pooled Neon URL | Use the direct connection string for setup commands, or the pooled one with psycopg defaults (already the case here). |
| Semantic search fails with a Gemini key error | Set `GOOGLE_API_KEY` in Render and redeploy. |
| Vector dimension mismatch after changing embeddings | Run `python -m database.rebuild_embeddings --confirm` to rebuild only the vector tables and contents. |
| `/docs` returns 404 | Expected with `APP_ENV=production`; set `ENABLE_DOCS=true` temporarily. |
| 401 after every restart | `SECRET_KEY` changed between deploys, or differs across instances. Existing tokens stop verifying. |

---

## Security notes

- Secrets (JWT keys, database URL, provider key) come from the environment. `.env` is
  git-ignored and excluded from the Docker image. If a key was ever committed, rotate
  it; removing the file from history does not invalidate the old key.
- Argon2id password hashing (3 iterations, 64 MB, parallelism 4) with upgrades on login.
  Signup requires at least 8 characters.
- Access and refresh tokens use different keys and a `type` claim; refresh tokens are
  exchanged for a new pair on every refresh.
- Chat routes look threads up by `thread_id` and `user_id`, so another user's thread
  returns `404`.
- Queries use SQLAlchemy expressions or parameterized `text()`; no string-built SQL
  except fixed identifiers.
- Unexpected exceptions are logged and returned as `{"detail": "Internal server error"}`.
  Debug mode and `/docs` are off by default in production.
- CORS is off unless `CORS_ORIGINS` is set, and then limited to that list.
- There are no upload endpoints; only the seed files in `app_data/` are read.
- Before a public launch: rate-limit `/auth/login`, add email verification, password
  reset and refresh-token revocation.

---

## Design notes

**Why state-driven pagination.** The agent stores `search_criteria`, `search_page`,
`search_pages`, and `search_total` in graph state. Follow-up pages reuse the original
filters, so "show me more" is one cheap call instead of a re-negotiated search, and the
model always knows whether more results exist.

**Why two middleware layers.** `SummarizeAndTrimMiddleware` keeps long chats inside the
token budget while preserving intent in a rolling summary; it also owns prompt
assembly (base prompt + saved preferences + summary + context marker). Keeping that in
one place means the system prompt is consistent on every turn.
`ToolCallValidationMiddleware` handles a provider quirk: some OpenAI-compatible
endpoints validate tool arguments against the JSON schema *before* returning the call,
so a malformed argument fails the whole request and the tool never runs. The middleware
detects that specific rejection, appends the provider's complaint as a correction, and
retries once.

**Why preferences are a separate store.** Chat history belongs to a thread; preferences
belong to a person. Namespacing the store by `user_id` lets a brand-new conversation
start already knowing the user's city, budget, and bedroom count.

**Why history is rebuilt from checkpoints.** Trimming replaces `state["messages"]`, so
the newest checkpoint no longer contains older turns. Reading checkpoint snapshots
oldest-to-newest and de-duplicating by message id reconstructs the full conversation
for the UI without a second message table.

**Why Markdown is escaped before rendering.** Assistant output can contain text derived
from documents or user prompts. Escaping HTML first, then parsing Markdown, keeps the
rich formatting while removing the injection surface.

**Why configuration lives in one settings object.** Database URL, secrets and model
settings are read and validated once, so the app cannot end up with a mix of hardcoded
defaults and half-loaded environment values.

**Why embeddings use Gemini.** The embedding model runs through Google's API instead
of loading a transformer locally, keeping the large model weights out of the Render
process. The API key is configured separately as `GOOGLE_API_KEY`; the Gemini API must
be reachable for embedding and search requests.

---

## Project structure

```
main.py                     # FastAPI app, lifespan, health/readiness, static mount
settings.py                 # centralized, validated configuration
assistant/
├── agent.py                # create_agent: model, tools, state, middleware, checkpointer, store
├── config.py               # lazy LLM client from settings
├── state.py                # RentalPropertyState (search + summary fields)
├── usercontext.py          # UserContext (user_id passed into tools)
├── system_promt.py         # grounding rules for the model
├── tools.py                # SQL search, details, cheapest match
├── embedding_tools.py      # semantic search + policy/license RAG tools
├── store_tools.py          # long-term preference read/write/merge
├── middlewire.py           # trim/summarize + tool-call validation middleware
└── chat.py                 # retrying message pipeline

api/
├── auth/security.py        # JWT creation/verification, Argon2 hashing, current-user dependency
├── router/auth.py          # signup, login, refresh
├── router/users.py         # /users/me, protected demo
├── router/chat.py          # chat CRUD, history reconstruction, agent invocation
└── models/                 # SQLAlchemy models + Pydantic schemas (user, chat, property)

database/
├── db.py                   # async engine, session factory, checkpointer, store
├── init_db.py              # safe, idempotent schema/extension/persistence setup
├── embedding.py            # lazy PGVector store, chunking, property/policy search
└── import_data.py          # idempotent seeding + idempotent vector indexing

frontend/                   # index.html, app.js, styles.css, vendor/marked.min.js
app_data/                   # seed listings, privacy policy, license agreement
tests/                      # settings, auth and API smoke tests (no external services)
Dockerfile                  # production image (non-root, healthcheck, PORT-aware CMD)
.dockerignore
docker-compose.yml          # local pgvector/pg17 for development only
.env.example                # every environment variable, documented
```

---

## Known limitations and next steps

- **Tests cover settings, tokens, health and static files only.** Chat ownership,
  pagination, preference merging and the agent loop still need integration tests.
- **No rate limiting or per-user quotas.**
- **Refresh tokens are stateless** and cannot be revoked individually before they
  expire. A token-version table would fix that.
- **Single-region data:** listings are seeded JSON, not a live feed.
- **Re-embedding is full-corpus:** rebuilding re-embeds all stored properties and policy
  documents through Gemini.
- **One embedding collection**, so changing `EMBEDDING_MODEL` or
  `EMBEDDING_DIMENSIONS` requires a rebuild.
- **No migrations:** the schema is created with `Base.metadata.create_all`. Adding a
  column or changing a type on an existing table is a manual `ALTER TABLE`.
