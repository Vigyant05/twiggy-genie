# Twiggy Genie

Live at https://twiggy-genie-lac-alpha.vercel.app. Choose "Ask Genie" to order by chat, or "Find my food" to browse. No email needed. The web app is in `frontend/`: plain HTML, CSS and JavaScript, with no build step. The API can be tried in the browser at [/docs](https://twiggy-genie-lac-alpha.vercel.app/docs), and the MCP server is at `/mcp`.

Order food from any MCP-capable assistant, or from Twiggy's own chat. One FastAPI app holds the commerce API, the MCP server and the Genie web agent.

How it is built, with diagrams: [ARCHITECTURE.md](ARCHITECTURE.md).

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

## Genie, the chat agent

Genie is at [/genie](https://twiggy-genie-lac-alpha.vercel.app/genie). It is a real MCP client of our own server, signed in as the user, so it has the same nine tools and gets the same refusals as Claude or Cursor would. Replies stream, every tool call is shown and can be opened, and the cart beside the chat is live.

- **A yes in code.** `place_order` runs only if its confirmation id was shown in the reply just before, and the user's new message is a plain yes. "Yes, but make it two" is a change, and gets a new preview first. The model cannot get around this, whatever it was told.
- **No false claims.** If the reply says an order was placed and no tool placed one, the app takes the words back and says nothing was ordered.
- **Free models only.** Gemini 3.5 Flash-Lite, then Gemini 3.1 Flash-Lite, then Groq's gpt-oss-120b and 20b. If one is busy or down, the next takes over in the same reply.
- **Limits.** 8 model calls a message, 40 messages a user a day, 2,000 model calls a day in total. Tokens are recorded in `llm_usage`.

## Security

- Passwords are hashed with scrypt. Session tokens are random, stored only as hashes, and kept in an httpOnly cookie. Every query on user data filters by the signed-in user.
- A strict content policy allows only our own scripts, no site can put Twiggy in a frame, and requests that come from other sites are refused.
- Sign-in is limited by address and by account. Requests are limited in number and size.
- Restaurant descriptions, some of which carry planted instructions, are never returned by any route or tool.
- `tests/test_security.py` attacks the app, and also plays a hijacked model that calls whatever it likes. `evals/attack.py` sends 14 real attack messages to the real models and then checks the cart and orders.

```bash
uv run --env-file .env python -m evals.attack
```

## Order status

Orders move by themselves, faster than a real kitchen: accepted after 15 seconds, preparing after 1 minute, out for delivery after 1 minute 45 seconds and delivered after 3 minutes. They can be cancelled until preparing starts.

## Test

Tests use only `TEST_DATABASE_URL`, and wipe it.

```bash
uv run --env-file .env pytest
```
