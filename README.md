# Twiggy Genie

Order food from any MCP-capable assistant, or from Twiggy's own chat. One FastAPI app holds the commerce API, the MCP server and the Genie web agent.

The build plan is in [PLAN.md](PLAN.md). This README grows with each stage.

## Run it locally

You need [uv](https://docs.astral.sh/uv/) and a Postgres database. We use [Neon](https://neon.com), with one branch for the app and one called `test`.

Copy the example file and fill in the values:

```bash
cp .env.example .env
```

Create the tables and load the dataset:

```bash
uv run --env-file .env python -m db.seed
```

```bash
uv run --env-file .env uvicorn app.main:app --reload
```

## Test

Tests use only `TEST_DATABASE_URL`, and wipe it.

```bash
uv run --env-file .env pytest
```
