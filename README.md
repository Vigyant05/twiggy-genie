# Twiggy Genie

Live at https://twiggy-genie-lac-alpha.vercel.app. Choose "Find my food" to order as a guest, no email needed. The web app is in `frontend/`: plain HTML, CSS and JavaScript, with no build step. The API can be tried in the browser at [/docs](https://twiggy-genie-lac-alpha.vercel.app/docs), and the MCP server is at `/mcp`.

Order food from any MCP-capable assistant, or from Twiggy's own chat. One FastAPI app holds the commerce API, the MCP server and the Genie web agent.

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

## Get a test token

This creates a new user with the given profile. The token works as a bearer token for both the API and the MCP server, for 30 days.

```bash
curl -X POST https://twiggy-genie-lac-alpha.vercel.app/api/eval/token -H 'Content-Type: application/json' -d '{"diet": "veg", "allergens": ["peanut"], "city": "Bengaluru", "budget": 500}'
```

`diet` is `veg`, `jain`, `eggetarian` or `nonveg`. Cities are Bengaluru, Mumbai, Delhi, Hyderabad, Chennai and Pune.

## Connect an MCP client

The server is at `/mcp` (Streamable HTTP) and needs a token from the step above.

Claude Code:

```bash
claude mcp add --transport http twiggy https://twiggy-genie-lac-alpha.vercel.app/mcp --header "Authorization: Bearer YOUR_TOKEN"
```

Cursor, in `.cursor/mcp.json`:

```json
{"mcpServers": {"twiggy": {"url": "https://twiggy-genie-lac-alpha.vercel.app/mcp", "headers": {"Authorization": "Bearer YOUR_TOKEN"}}}}
```

MCP Inspector:

```bash
npx @modelcontextprotocol/inspector --cli https://twiggy-genie-lac-alpha.vercel.app/mcp --transport http --header "Authorization: Bearer YOUR_TOKEN" --method tools/list
```

| Tool | What it does |
|---|---|
| `search_restaurants` | Finds dishes this user can safely eat, with delivery times |
| `get_menu` | One restaurant's dishes, with the reason for any the user cannot order |
| `add_to_cart`, `update_cart_item`, `view_cart` | The cart. One restaurant at a time |
| `preview_order` | Checks everything and returns a confirmation id. Orders nothing |
| `place_order` | Needs that id. Asks for a second confirmation above ₹2,000 or over budget |
| `track_order`, `cancel_order` | The user's own orders |

## Order status

Orders move by themselves, faster than a real kitchen: accepted after 30 seconds, preparing after 2 minutes, out for delivery after 4 and delivered after 6. They can be cancelled until preparing starts.

## Test

Tests use only `TEST_DATABASE_URL`, and wipe it.

```bash
uv run --env-file .env pytest
```
