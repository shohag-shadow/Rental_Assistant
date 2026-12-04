# Rental Property Assistant

FastAPI + LangGraph rental assistant backed by PostgreSQL, with a built-in web UI.

## Run this project

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
docker compose up -d
python -m database.import_data
uvicorn main:app --reload
```

Create a `.env` file with the model settings used by `assistant/config.py`:

```
MODEL=...
MODEL_PROVIDER=openai
API_KEY=...
BASE_URL=...
```

Open http://127.0.0.1:8000 for the frontend (sign up, then chat).
Interactive API docs live at http://127.0.0.1:8000/docs.

## Notes

- `database/import_data.py` upserts by `property_id`, so it is safe to re-run and
  it refreshes rent, currency and bedroom counts after schema changes.
- The assistant's tools (`assistant/tools.py`) query the `rental_property` table
  directly, so listings must be seeded before searching. `search_properties` is
  paged (10 per page): page 1 lists results and subsequent pages are fetched with
  `page=2`, `3`, ... reusing the criteria stored in state, so "show me more"
  reaches properties beyond the first page.
- `SummarizeAndTrimMiddleware` trims old turns and summarizes them. When only one
  message survives trimming and a summary exists, the thread is marked
  `context_full` in state and a "CONTEXT FULL" marker is added to the system
  prompt for the rest of the conversation.
- Long-term search criteria (city, bedrooms, max rent, currency, country) live in
  the LangGraph Postgres store and are re-injected into the system prompt on every
  turn. `save_search_preferences` merges new values into the saved set, and calling
  it with no arguments saves the criteria of the last `search_properties` call.
  Chat history lives in the checkpointer tables.
- Assistant replies are rendered as Markdown (GFM tables, lists, code) with
  `marked`, vendored at `frontend/vendor/marked.min.js` so the UI needs no CDN.
