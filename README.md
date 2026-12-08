# Rent Assist — Conversational Rental Property Assistant

A full-stack, production-shaped AI assistant for finding rental homes in South Asia.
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
- [Quick start](#quick-start)
- [Configuration](#configuration)
- [API reference](#api-reference)
- [Agent tools](#agent-tools)
- [Data and seeding](#data-and-seeding)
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

- **Structured SQL search** over 1,100 listings: city (case-insensitive partial
  match), minimum bedrooms, maximum rent, optional currency and country filters.
- **Paged results** (10 per page) ordered by rent then `property_id`. Page 2+ reuses
  the criteria stored in graph state, so *"show me more"* works without repeating
  filters, and the model is told exactly how many results remain.
- **Helpful empty states**: when nothing matches, the tool returns the list of cities
  that actually have listings.
- **Semantic search with pgvector**: property descriptions, amenities, and policies are
  embedded with `sentence-transformers/all-MiniLM-L6-v2` (CPU, normalized) and searched
  by cosine relevance, with hard metadata pre-filters for city, exact bedrooms, exact
  bathrooms, and max rent.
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
- **Auto-generated OpenAPI docs** at `/docs` and a `/health` endpoint.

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

### Data pipeline

- **Idempotent seeding**: validates each JSON record with Pydantic, skips invalid rows
  with a report, and upserts by `property_id` using PostgreSQL
  `ON CONFLICT DO UPDATE`.
- **Vector indexing on import**: enables the `vector` extension, creates tables, and
  embeds descriptions, amenities, and policy rules as chunked documents
  (500-char chunks, 50-char overlap) with rich metadata.
- **Seed corpus**: 1,100 listings across 38 cities in 6 countries (Bangladesh, India,
  Sri Lanka, Nepal, Pakistan, Bhutan) and 6 currencies (BDT, INR, LKR, NPR, PKR, BTN).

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
│  /auth  /users  /chats  /health  /docs  + static frontend mount      │
└───────────────┬───────────────────────────────┬──────────────────────┘
                │                               │
┌───────────────▼──────────────┐  ┌─────────────▼──────────────────────┐
│  LangGraph agent             │  │  Async SQLAlchemy 2.0              │
│  create_agent + middleware   │  │  users · chats · rental_property   │
│  ┌────────────────────────┐  │  └─────────────┬──────────────────────┘
│  │ Summarize & trim       │  │                │
│  │ Tool-call validation   │  │  ┌─────────────▼──────────────────────┐
│  └────────────────────────┘  │  │  PostgreSQL 17 + pgvector          │
│  7 tools · state · store     │  │  checkpoints · long-term store     │
└───────────────┬──────────────┘  │  vector collection: rental_listings│
                │                 └────────────────────────────────────┘
┌───────────────▼──────────────────────────────────────────────────────┐
│  LLM provider (OpenAI-compatible, configurable via .env)             │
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

---

## Tech stack

| Layer            | Technology                                                                 |
| ---------------- | -------------------------------------------------------------------------- |
| API              | FastAPI, Uvicorn, Pydantic v2                                              |
| Agent            | LangGraph, LangChain (`create_agent`, middleware, tools, runtime)           |
| Persistence      | PostgreSQL 17, pgvector, async SQLAlchemy 2.0, `psycopg` 3                  |
| Agent state      | LangGraph Postgres checkpointer + Postgres long-term store                  |
| Retrieval        | `langchain-postgres` PGVector, `sentence-transformers/all-MiniLM-L6-v2`     |
| Documents        | `PyPDFLoader`, `TextLoader`, `RecursiveCharacterTextSplitter`               |
| Auth             | PyJWT, `pwdlib` with Argon2                                                 |
| Frontend         | Vanilla JS, hand-written CSS, vendored `marked` (no framework, no bundler)   |
| Infrastructure   | Docker Compose (pgvector/pg17), `.env` configuration                        |

---

## Quick start

**Prerequisites:** Python 3.11+, Docker with Compose.

```bash
# 1. Start PostgreSQL with pgvector
docker compose up -d

# 2. Create an environment and install dependencies
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

# 3. Configure the model provider (see Configuration below)
#    create a .env file in the project root

# 4. Seed listings and build the vector index
python -m database.import_data

# 5. Run the app
uvicorn main:app --reload
```

Then open:

- **App:** http://127.0.0.1:8000 — sign up, then chat.
- **API docs:** http://127.0.0.1:8000/docs
- **Health:** http://127.0.0.1:8000/health

> The first import downloads the embedding model (~90 MB) and embeds all 1,100
> listings, so it takes a minute or two. Both the SQL rows and the vector chunks are
> required — search tools query them, not the JSON file.

---

## Configuration

Settings are read from `.env` (loaded by `assistant/config.py`):

| Variable         | Default              | Purpose                                      |
| ---------------- | -------------------- | -------------------------------------------- |
| `MODEL`          | `openai/gpt-oss-20b` | Chat model name                              |
| `MODEL_PROVIDER` | `openai`             | LangChain provider id                        |
| `API_KEY`        | —                    | Provider API key                             |
| `BASE_URL`       | —                    | Base URL for OpenAI-compatible endpoints     |

The model runs at `temperature=0.2` with a 10-second timeout for predictable, grounded
answers.

The database URL is fixed in `database/db.py`
(`postgresql+psycopg://app:app@localhost:5432/rental_property`) and matches
`docker-compose.yml`.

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
| `GET`    | `/health`                   | Liveness probe                                       |

All `/chats` and `/users` routes require `Authorization: Bearer <access_token>`.
Access tokens live 15 minutes; the frontend silently refreshes and retries once on
`401`.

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
├── properties.json        # 1,100 listings (validated by PropertyCreate)
├── privacy_policy.pdf     # embedded as type="privacy"
└── license_agreement.txt  # embedded as type="license"
```

`python -m database.import_data`:

1. Enables the `vector` extension and creates tables.
2. Validates every record with `PropertyCreate`; invalid rows are reported and skipped.
3. Upserts by `property_id` (`ON CONFLICT DO UPDATE`), so re-running refreshes rent,
   currency, and room counts after schema changes.
4. Builds the `rental_listings` vector collection from description, amenities, and
   policy chunks, each tagged with `property_id`, city, bedrooms, bathrooms, rent, and
   a `type` (`details` / `amenities` / `policy`).

The structured columns power `search_properties`; the vectors power
`semantic_search_properties`. The app assumes both have been seeded.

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

---

## Project structure

```
main.py                     # FastAPI app, lifespan (DB, checkpointer, store, agent), static mount
assistant/
├── agent.py                # create_agent: model, tools, state, middleware, checkpointer, store
├── config.py               # LLM configuration from .env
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
├── embedding.py            # PGVector store, chunking, property/policy search
└── import_data.py          # idempotent seeding + vector indexing

frontend/                   # index.html, app.js, styles.css, vendor/marked.min.js
app_data/                   # seed listings, privacy policy, license agreement
docker-compose.yml          # pgvector/pg17 with healthcheck and persistent volume
```

---

## Known limitations and next steps

- **No automated tests** yet — the natural next step is pytest coverage for auth,
  chat ownership, pagination, and preference merging.
- **No migrations:** schema is created with `Base.metadata.create_all` at startup;
  Alembic would make schema changes safer.
- **Vector re-seeding:** rows upsert cleanly, but re-running the importer appends
  embedding chunks. Reset the collection (or the Compose volume) to fully rebuild.
- **No rate limiting, CORS policy, or per-user quotas** — fine for local use, needed
  for public deployment.
- **Single-region data:** listings are seeded JSON, not a live feed; a scraper or
  partner API plus a scheduled re-index is the obvious production extension.
