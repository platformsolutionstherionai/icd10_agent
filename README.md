# ICD-10 Coding Agent

A production-ready multi-LLM AI agent that maps free-text clinical diagnoses
to ICD-10 codes using a LangGraph pipeline (Extraction → Retrieval → Reasoning →
Validation) backed by a Neo4j knowledge graph of all 73,894 ICD-10-CM codes.

---

## Quick Start (Docker — zero install)

Everything — Neo4j, the ICD-10 data, and the FastAPI service — runs in Docker.
You only need Docker Desktop.

```bash
# 1. Set your LLM API key in .env (edit the GEMINI_API_KEY line)

# 2. Start everything
docker compose up -d --build

# 3. Watch the first-boot KG load (~90 seconds)
docker compose logs -f neo4j
```

On first boot the `icd10_neo4j` container self-bootstraps:
- Starts Neo4j, waits for it to accept Bolt connections
- Checks for a `_LoadMarker` node
- If missing, runs `load.cypher` against the bundled CSVs in `/var/lib/neo4j/import/`
- Hands control back to Neo4j so the container stays alive

Subsequent boots skip the bootstrap (idempotent) and come up in ~10 seconds.

Once running:

- API → http://localhost:8000
- Chat UI → http://localhost:8000
- Neo4j Browser → http://localhost:7474 (user `neo4j` / pass `Welcome1`)
- Swagger docs → http://localhost:8000/docs

### Test the API

```bash
curl -X POST http://localhost:8000/api/v1/code \
  -H "Content-Type: application/json" \
  -H "X-API-Key: test-api-key-123" \
  -d '{"diagnoses":[{"id":"d1","description":"type 2 diabetes with kidney disease"}]}'
```

---

## Data Persistence

| Path in project    | What it holds                            | Git-tracked |
|--------------------|------------------------------------------|-------------|
| `neo4j_init/`      | Bootstrap CSVs + load script (13 MB)     | ✅          |
| `neo4j_data/`      | Live Neo4j DB files (bind-mounted)       | ❌          |
| `logs/`            | Server logs (rotating, 10 MB × 5 files)  | ❌          |

The project is fully self-contained — clone it, run `docker compose up -d --build`,
and the complete KG is rebuilt from the bundled CSVs.

---

## Local Development (without Docker)

Requires Python 3.12+ and a running Neo4j at `neo4j://127.0.0.1:7687`.

```bash
pip install -r requirements.txt
pip install -r requirements-dev.txt   # for tests

# Populate a local Neo4j from the bundled CSVs:
#   1. Copy everything in ./neo4j_init/ to your Neo4j import/ folder
#   2. Run load.cypher via cypher-shell or Neo4j Browser

# Start the server
python -m uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload

# Run the test suite
pytest
```

---

## Re-exporting the KG (regenerate CSVs from a running Neo4j)

If you update the knowledge graph and want to refresh the bundled CSVs:

```bash
python scripts/export_kg_to_csv.py
```

This rewrites everything in `./neo4j_init/` from whatever Neo4j is at
`neo4j://127.0.0.1:7687`.

---

## Architecture

```
FastAPI (app/main.py)
      │
      ▼
LangGraph StateGraph (graph/graph.py)
      │
  ┌───┴───────────────────────────────────┐
  │                                       │
Extraction → Retrieval → Reasoning → Validation
  (LLM)       (Neo4j)      (LLM)      (KG check)
              │
              ▼
       ICD10Chapter → ICD10Category → ICD10Subcategory → ICD10Code
                                (Neo4j KG)
```

- **Extraction** — LLM parses free-text diagnosis into normalized medical entities
- **Retrieval** — Progressive multi-strategy keyword search against the KG
  (AND → drop-one → pairs → OR fallback)
- **Reasoning** — LLM selects the best code from KG candidates only
- **Validation** — 4 anti-hallucination gates: null check, `kg_pool`
  membership, batch Cypher validation, min-confidence threshold

---

## Environment Variables

See `.env` for all settings. The most important are:

| Var                     | Purpose                               |
|-------------------------|---------------------------------------|
| `LLM_PROVIDER`          | `gemini` / `openai` / `anthropic`     |
| `LLM_MODEL`             | e.g. `gemini-2.5-flash`               |
| `GEMINI_API_KEY`        | Your Google AI Studio key             |
| `API_KEYS`              | Comma-separated API keys for clients  |
| `LANGCHAIN_TRACING_V2`  | `true` to enable LangSmith            |
| `LANGCHAIN_API_KEY`     | LangSmith key (if tracing on)         |
| `NEO4J_URI/USER/PWD`    | DB connection                         |
