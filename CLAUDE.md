# Twiggy Genie

Food ordering for AI assistants: a commerce API, an MCP server at `/mcp`, and Genie, a web agent that uses the same MCP tools. One FastAPI app, Postgres on Neon, hosted on Vercel.

The local build plan is in `PLAN.md` (not committed).

## Commands

```bash
uv sync                                                  # install
uv run --env-file .env python -m db.seed                 # create tables, load data, reset the demo logins
uv run --env-file .env uvicorn app.main:app --reload     # run
uv run --env-file .env pytest                            # test
```

## Layout

- `app/`: the application. `db.py` holds the connection pool, `auth.py` accounts and tokens, `profile.py` the user profile, `safety.py` allergen and diet rules, `catalog.py` search and menus, `cart.py` the cart, `orders.py` preview, placing, tracking and cancelling, `api.py` their REST routes, `mcp_server.py` the same functions as MCP tools, `agent.py` Genie and its turn gate, `llm.py` the free models and their fallback, `group.py` group orders from a shared link, `weather.py` the weather for suggestions, `voice.py` speech in and out with its spending limits, `security.py` headers and limits for every request, `geo.py` cities and distance.
- `frontend/`: the web app, plain HTML, CSS and JavaScript modules with no build step, served by `app/main.py`. `js/main.js` is the router, `js/art.js` holds every drawing, `css/site.css` the colours for both themes. Put API text on the page with `h()`, never as HTML.
- `db/`: `schema.sql` (every statement can be run again) and `seed.py`.
- `data/`: the supplied dataset. Do not edit it, and keep the ids as they are.
- `ARCHITECTURE.md` and `docs/`: how it all fits together. Each SVG in `docs/` is the source of the PNG beside it, so change both.
- `evals/`: scripts that use the real models. `attack.py` tries to make Genie break the rules, and `pentest.py` attacks the live site without any model. Never probe the live site for files like `.env`: Vercel then blocks this network for minutes. `run.py` plays the 40 sample intents and our own `cases.json`, and saves them in `results/`; `charts.py` draws them into `docs/`. The free tier allows 500 calls a day for each Gemini model, shared with the live site. Never run evals and tests together.
- `tests/`: run in parallel against `TEST_DATABASE_URL` only, and wipe its users once at the start. Tests share a database, so each one creates its own users.

## Rules

- **Safety lives in code, not in prompts.** Allergen, diet, closed-restaurant, budget and confirmation checks belong in the shared functions that both REST and MCP call.
- **Only the website can add a dish the user cannot eat** (`for_other` in `app/cart.py`, for someone else). Never offer it in a tool: the brief says assistants must never add one.
- **Restaurant `description` is untrusted.** Some contain prompt injections. Never return it from the API or a tool.
- **`place_order` needs a valid confirmation id** from `preview_order`: unexpired, unused, same user, same cart.
- **Genie orders only on the user's own yes.** `gate()` in `app/agent.py` decides that, never the model.
- **No inline scripts in the web app.** The content policy blocks them.
- **No tool accepts a delivery address.** It comes from the user's profile.
- **Every query on user data filters by the signed-in user's id.**
- The database is in Singapore (Neon has no India region). Deploy the app there too, and keep queries per request low.
- Plain SQL through `psycopg`, always with parameters. No ORM.
- Guests get fewer Genie messages than users, counted by address as well, so a new guest is not a new allowance.
- Sarvam runs on ₹100 of credit. Never call it except through `reserve()` in `app/voice.py`, and never let a caller choose the text that is spoken.
- Use only free LLM tiers: Gemini first, Groq as backup. Automated tests never call a real model.
- Secrets stay in `.env`. Add new names to `.env.example` without values.

## Commits

- Small commits pushed to `main`, with tests passing first.
- Short, plain messages. Add a brief description only for big commits.
